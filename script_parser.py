#!/usr/bin/env python3
"""Eragon (2006) BrCamp.wad Script/LayOut Parser.

Parses the WAD archive format for BrCamp.wad:
- WAD container (header + directory)
- SCT (Script Container) resource: OBJ records, NTV/STE/EVT event scripts
- ADAT (Animation/Event Data) resources

Outputs:
- brcamp_obj_transcript.txt   Human-readable OBJ listing
- brcamp_evt_transcript.txt   Human-readable EVT script listing
- brcamp_adat_transcript.txt  Human-readable ADAT listing
- brcamp_summary.json         Machine-readable summary
"""

import struct
import re
import json
import os
import sys
from collections import defaultdict, OrderedDict

WAD_PATH = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad"
OUT_DIR = os.path.dirname(os.path.abspath(__file__))

# ─── WAD Reader ────────────────────────────────────────────────────────────────

def read_wad(path):
    """Read a WAD file, returning (data, info, resources).

    Layout:
      +0x00  sig (8 bytes "wad\\x00pc\\x00\\x00")
      +0x08  version (u32)
      +0x0C  total_size (u32)
      +0x10  total_size2 (u32, dup)
      +0x14  zero (u32)
      +0x18  zero (u32)
      +0x1C  num_files (u32)
      +0x20  num_files2 (u32, dup)
      +0x24  directory end / first record offset
      +0x28  directory begins: num_files records of 8 bytes
             each record: (resource_header_offset u32, seq_id u32)
      Each resource_header_offset points to a 16-byte resource header:
             (typeflag u32, size u32, data_offset u32, zero u32)
      The resource content lives at data_offset..data_offset+size.
    """
    with open(path, "rb") as f:
        data = f.read()

    sig = data[0:8]
    assert sig == b"wad\x00pc\x00\x00", f"Not a WAD: {sig!r}"
    version = struct.unpack_from("<I", data, 8)[0]
    total_size = struct.unpack_from("<I", data, 12)[0]
    num_files = struct.unpack_from("<I", data, 28)[0]
    header_size = struct.unpack_from("<I", data, 36)[0]
    dir_start = 0x28

    resources = []
    for i in range(num_files):
        d_off = dir_start + i * 8
        hdr_off, seq_id = struct.unpack_from("<II", data, d_off)
        if hdr_off + 16 > len(data):
            resources.append(None)
            continue
        typeflag, rsize, data_offset, zero = struct.unpack_from("<IIII", data, hdr_off)
        content = data[data_offset:data_offset + rsize] if data_offset + rsize <= len(data) else b""
        magic = content[:4] if len(content) >= 4 else b""
        resources.append({
            "index": i, "id": seq_id, "header_offset": hdr_off,
            "typeflag": typeflag, "size": rsize, "data_offset": data_offset,
            "magic": magic, "content": content,
        })

    return data, {
        "version": version, "total_size": total_size,
        "num_files": num_files, "header_size": header_size,
        "dir_start": dir_start,
    }, resources


def classify_resource(res):
    """Return a human-readable resource type string based on content magic."""
    if res is None:
        return "NONE"
    magic = res["magic"]
    magic_map = {
        b"SCT\x00": "SCT_SCRIPT",
        b"adat": "ADAT_ANIM",
        b"aniz": "ANIZ_ANIM",
        b"NM40": "NM40_NAVMESH",
        b"NAVM": "NAVM_DATA",
        b"PCPB": "PCPB_MESH",
        b"PCIM": "PCIM_IMAGE",
        b"DBDB": "DBDB_DATABASE",
        b"TBLB": "TBLB_TABLE",
        b"BSH\x00": "BSH_SHADER",
        b"brxb": "BRXB_CINEMATIC",
        b"AMP\x00": "AMP_AUDIO",
        b"play": "PLAY_PLAYLIST",
        b"arpc": "ARPC_SCRIPT",
        b"OBSS": "OBSS_SCRIPT",
        b"////": "COMMENT",
        b"\xac\x00\x00\xac": "AUDIO_AC",
        b"\xa1\x00\x00\xa1": "AUDIO_A1",
    }
    return magic_map.get(magic, f"UNKNOWN_BYTES={magic.hex()}")


# ─── SCT (Script Container) ────────────────────────────────────────────────────

TYPECLASS_SEMANTICS = {
    0xA57CCC31: "Path_waypoint",
    0x04713453: "Camera_dummy",
    0xDEADBEEF: "UI_dialog/instance",
    0x1893D114: "Player_bone/limb",
    0x93CA7B3E: "Camera_trigger",
    0xC43EEECB: "Brain_script",
    0xF758F803: "Enemy_instance",
    0xCA2F5944: "World_prop",
    0xAAF56F81: "Camera_spline",
    0xD16E669F: "Camera_barrier",
    0x3DD6C761: "Item_prop",
    0xF66E6009: "Magic_target",
    0xC8AF46C9: "WorldPropObj_model",
    0x44C5252D: "IGC_cutscene",
    0x383844BE: "Door_barrier",
    0x10888BAA: "Init_player1",
    0x4F8F7195: "Init_player2",
}

# Types whose OBJ header carries a world-space transform.
# Standard layout (shared by most): position at +0x24 (x,y,z), +
# rotation/scale at +0x38.
POSITION_TYPES = {
    0xA57CCC31, 0x04713453, 0xF758F803, 0xCA2F5944, 0xD16E669F,
    0x3DD6C761, 0xF66E6009, 0xC8AF46C9, 0xAAF56F81, 0x10888BAA,
    0x4F8F7195, 0x383844BE,
}


class SCTParser:
    """Parse the SCT resource: OBJ records, NTV/STE/EVT event scripts."""

    def __init__(self, sct_data):
        self.data = sct_data
        self.size = len(sct_data)
        self.header = self._parse_header()
        self.obj_records = []
        self.obj_by_type = defaultdict(list)
        self.ntv_entries = []
        self.ste_blocks = []
        self.evt_blocks = []
        self.string_table = []
        self.str_entries = []
        self.f1_to_name = {}
        self._parse()

    def _parse_header(self):
        d = self.data
        h = {}
        h["magic"] = d[0:4]
        h["version"] = struct.unpack_from("<I", d, 4)[0]
        h["total_size"] = struct.unpack_from("<I", d, 8)[0]
        h["header_size"] = struct.unpack_from("<I", d, 12)[0]
        h["section_offsets"] = [struct.unpack_from("<I", d, 0x14 + i * 4)[0] for i in range(6)]
        h["count"] = struct.unpack_from("<I", d, 0x2C)[0]
        return h

    def _parse(self):
        self._find_obj_records()
        self._parse_ntv_table()
        self._find_ste_evt()
        self._build_string_table()
        self._associate_names()

    def _find_obj_records(self):
        for m in re.finditer(b"OBJ\x00", self.data):
            o = m.start()
            if o + 0x20 > self.size:
                continue
            rec = self._parse_obj(o)
            if rec:
                self.obj_records.append(rec)
                self.obj_by_type[rec["typeclass"]].append(rec)

    def _parse_obj(self, off):
        d = self.data
        if off + 0x14 > self.size:
            return None

        sentinel = struct.unpack_from("<I", d, off + 0x0C)[0]
        if sentinel != 0xBBBBBBBB and sentinel != 0xFFFFFFFF:
            return None

        typeclass = struct.unpack_from("<I", d, off + 0x10)[0]
        guid = d[off + 4:off + 12]
        f14 = struct.unpack_from("<I", d, off + 0x14)[0]
        f18 = struct.unpack_from("<I", d, off + 0x18)[0]
        f1C = struct.unpack_from("<I", d, off + 0x1C)[0]

        rec = {
            "sct_offset": off,
            "guid": guid.hex(),
            "sentinel": sentinel,
            "typeclass": typeclass,
            "semantics": TYPECLASS_SEMANTICS.get(typeclass, "unknown"),
            "f14": f14,
            "f18": f18,
            "f1C": f1C,
            "name": None,
        }

        # Determine record size by looking at the next OBJ marker, capped
        next_obj = self.data.find(b"OBJ\x00", off + 4)
        if next_obj < 0 or next_obj - off > 0x4000:
            next_obj = off + 0x100
        rec["raw_size"] = next_obj - off
        rec["raw"] = d[off:next_obj]

        # Extract position and type-specific fields
        self._extract_obj_fields(rec)
        return rec

    def _extract_obj_fields(self, rec):
        raw = rec["raw"]
        tc = rec["typeclass"]
        sz = len(raw)
        rec["position"] = None
        rec["rotation"] = None
        rec["scale"] = None
        rec["extra_fields"] = {}

        base = 0x24
        if tc in POSITION_TYPES and base + 12 <= sz:
            f1 = struct.unpack_from("<f", raw, base)[0]
            f2 = struct.unpack_from("<f", raw, base + 4)[0]
            f3 = struct.unpack_from("<f", raw, base + 8)[0]
            if self._looks_like_position(f1, f2, f3):
                rec["position"] = {"x": f1, "y": f2, "z": f3}

        # Rotation angle (radians) at +0x38 for the types that carry it
        if tc in (0xF758F803, 0xD16E669F, 0xCA2F5944) and 0x38 + 4 <= sz:
            ang = struct.unpack_from("<f", raw, 0x38)[0]
            if -20.0 < ang < 20.0 and ang != 0.0:
                rec["rotation"] = {"yaw_rad": ang, "yaw_deg": ang * 180.0 / 3.14159265}

        # Camera dummy: second corner/box coordinate at +0x30
        if tc == 0x04713453 and 0x30 + 12 <= sz:
            f1 = struct.unpack_from("<f", raw, 0x30)[0]
            f2 = struct.unpack_from("<f", raw, 0x34)[0]
            f3 = struct.unpack_from("<f", raw, 0x38)[0]
            if self._looks_like_position(f1, f2, f3):
                rec["extra_fields"]["corner2"] = {"x": f1, "y": f2, "z": f3}

        # f14 / f18 / f1C passthrough
        rec["extra_fields"]["f14"] = rec["f14"]
        rec["extra_fields"]["f18"] = f"0x{rec['f18']:08X}"

        if tc == 0xAAF56F81 and sz >= 0x40:
            # Camera spline: keypoints are x,y,z triples at +0x40, count at +0x38
            count_f = struct.unpack_from("<I", raw, 0x38)[0]
            count = min(count_f, 64)
            pts = []
            for k in range(count):
                po = 0x40 + k * 12
                if po + 12 > sz:
                    break
                px, py, pz = struct.unpack_from("<fff", raw, po)
                pts.append({"x": px, "y": py, "z": pz})
            if pts:
                rec["position"] = None
                rec["extra_fields"]["spline_point_count"] = count_f
                rec["extra_fields"]["spline_points"] = pts

    @staticmethod
    def _looks_like_position(x, y, z):
        if not all(-10000 < v < 10000 for v in (x, y, z)):
            return False
        if x == 0 and y == 0 and z == 0:
            return False
        if abs(x) < 0.001 and abs(y) < 0.001 and abs(z) < 0.001:
            return False
        return True

    def _parse_ntv_table(self):
        """Parse the NTV (Native/Name Table) at SCT+0x34."""
        d = self.data
        if d[0x34:0x38] != b"NTV\x00":
            return
        count = struct.unpack_from("<I", d, 0x38)[0]
        # NTV entries are at SCT+0x3C, each 12 bytes (3 x u32)
        entry_start = 0x3C
        for i in range(count):
            off = entry_start + i * 12
            if off + 12 > self.size:
                break
            v0 = struct.unpack_from("<I", d, off)[0]
            v1 = struct.unpack_from("<I", d, off + 4)[0]
            v2 = struct.unpack_from("<I", d, off + 8)[0]
            self.ntv_entries.append({
                "index": i, "offset": off,
                "val0": v0, "val1": v1, "val2": v2,
            })

    def _find_ste_evt(self):
        """Find all STE and EVT blocks."""
        for m in re.finditer(b"STE\x00", self.data):
            o = m.start()
            if o + 16 > self.size:
                continue
            count = struct.unpack_from("<I", self.data, o + 4)[0]
            f1 = struct.unpack_from("<I", self.data, o + 8)[0]
            f2 = struct.unpack_from("<I", self.data, o + 12)[0]
            self.ste_blocks.append({
                "offset": o, "count": count, "f1": f1, "f2": f2,
            })

        for m in re.finditer(b"EVT\x00", self.data):
            o = m.start()
            if o + 12 > self.size:
                continue
            evt_id = struct.unpack_from("<I", self.data, o + 4)[0]
            zero = struct.unpack_from("<I", self.data, o + 8)[0]
            # Find end: next NTV/STE/EVT/OBJ tag
            end = self.size
            for tag in (b"NTV\x00", b"STE\x00", b"EVT\x00", b"OBJ\x00", b"FNC\x00"):
                nxt = self.data.find(tag, o + 4)
                if 0 < nxt < end:
                    end = nxt
            bytecode = self.data[o + 12:end]
            self.evt_blocks.append({
                "offset": o, "id": evt_id, "zero": zero,
                "bytecode": bytecode, "bytecode_offset": o + 12,
            })

    def _build_string_table(self):
        """Build the f1->name map from the STR table (SCT+0x6E880).

        STR table layout:
          'STR\x00'
          count (u32)
          stride/flag (u32)
          string_pool_offset (u32)  [SCT-relative]
          entries: count x (f1 u32, string_offset u32)
        """
        self.f1_to_name = {}
        self.str_entries = []
        # Locate the STR table: it is referenced by section_offset[1].
        str_table_off = self.header["section_offsets"][1]
        if self.data[str_table_off:str_table_off + 4] == b"STR\x00":
            count = struct.unpack_from("<I", self.data, str_table_off + 4)[0]
            stride = struct.unpack_from("<I", self.data, str_table_off + 8)[0]
            pool_off = struct.unpack_from("<I", self.data, str_table_off + 12)[0]
            for i in range(count):
                e = str_table_off + 16 + i * 8
                if e + 8 > self.size:
                    break
                f1, s_off = struct.unpack_from("<II", self.data, e)
                name = None
                if 0 <= s_off < self.size:
                    end = self.data.find(b"\x00", s_off)
                    if end > s_off:
                        try:
                            name = self.data[s_off:end].decode("ascii", "replace")
                        except UnicodeDecodeError:
                            name = None
                self.str_entries.append({"f1": f1, "offset": s_off, "name": name})
                if name:
                    self.f1_to_name[f1] = name

    def _associate_names(self):
        """Associate each OBJ record with a name via GUID[4:8] -> STR f1 lookup."""
        for rec in self.obj_records:
            guid_lo = struct.unpack_from("<I", bytes.fromhex(rec["guid"]), 4)[0]
            name = self.f1_to_name.get(guid_lo)
            rec["name"] = name


# ─── EVT Bytecode Disassembler ─────────────────────────────────────────────────

def _disassemble_evt_legacy(bytecode, bytecode_offset, string_table):
    """Disassemble EVT bytecode into a list of (offset, mnemonic, args) tuples."""
    lines = []
    pos = 0
    bc = bytecode

    while pos < len(bc):
        off = bytecode_offset + pos
        b = bc[pos]

        if b == 0x33:
            # STORE: push literal value (4 bytes follow)
            if pos + 5 <= len(bc):
                val = struct.unpack_from("<I", bc, pos + 1)[0]
                fval = struct.unpack_from("<f", bc, pos + 1)[0]
                lines.append((off, "STORE", f"0x{val:08X} ({val}) [float={fval:.6f}]"))
                pos += 5
            else:
                lines.append((off, "TRUNCATED", f"0x{b:02X}"))
                pos = len(bc)

        elif b == 0x23:
            # PUSH: push value (4 bytes)
            if pos + 5 <= len(bc):
                val = struct.unpack_from("<I", bc, pos + 1)[0]
                lines.append((off, "PUSH", f"0x{val:08X} ({val})"))
                pos += 5
            else:
                lines.append((off, "TRUNCATED", f"0x{b:02X}"))
                pos = len(bc)

        elif b == 0x0B:
            # CALL: function call (2 byte cmd + 2 byte arg)
            if pos + 5 <= len(bc):
                cmd = struct.unpack_from("<H", bc, pos + 1)[0]
                arg = struct.unpack_from("<H", bc, pos + 3)[0]
                lines.append((off, "CALL", f"func=0x{cmd:04X} arg=0x{arg:04X}"))
                pos += 5
            else:
                lines.append((off, "TRUNCATED", f"0x{b:02X}"))
                pos = len(bc)

        elif b == 0x07:
            # TRIG: trigger (2 byte id)
            if pos + 3 <= len(bc):
                tid = struct.unpack_from("<H", bc, pos + 1)[0]
                lines.append((off, "TRIG", f"0x{tid:04X}"))
                pos += 3
            else:
                lines.append((off, "TRUNCATED", f"0x{b:02X}"))
                pos = len(bc)

        elif b == 0xCF:
            lines.append((off, "OP_CF", ""))
            pos += 1
        elif b == 0xF2:
            lines.append((off, "OP_F2", ""))
            pos += 1
        elif b == 0xF6:
            lines.append((off, "OP_F6", ""))
            pos += 1
        elif b == 0x63:
            lines.append((off, "OP_63", ""))
            pos += 1
        elif b == 0x01:
            lines.append((off, "OP_01", ""))
            pos += 1
        elif b == 0x05:
            lines.append((off, "OP_05", ""))
            pos += 1
        elif b == 0x03:
            lines.append((off, "OP_03", ""))
            pos += 1
        elif b == 0x04:
            lines.append((off, "OP_04", ""))
            pos += 1
        else:
            # Unknown opcode: treat next 4 bytes as data if they look like values
            if pos + 5 <= len(bc):
                val = struct.unpack_from("<I", bc, pos + 1)[0]
                lines.append((off, f"OP_{b:02X}", f"data=0x{val:08X}"))
                pos += 5
            else:
                lines.append((off, f"OP_{b:02X}", f"byte=0x{b:02X}"))
                pos += 1

    return lines


# Opcode map recovered from the actual VM dispatcher at Eragon.exe:004D1E40.
# The low two bits select a memory bank; the upper six bits select the operation.
VM_ZERO_OPERAND = {
    0x00: "RETURN", 0x08: "LOAD_FRAME", 0x0F: "ADD_I", 0x10: "SUB_I",
    0x11: "MUL_I", 0x12: "DIV_I", 0x13: "MOD_I", 0x14: "NEG_I",
    0x15: "INC_I", 0x16: "DEC_I", 0x17: "ADD_F", 0x18: "SUB_F",
    0x19: "MUL_F", 0x1A: "DIV_F", 0x1C: "NEG_F", 0x1D: "INC_F",
    0x1E: "DEC_F", 0x1F: "NOT", 0x20: "AND", 0x21: "OR",
    0x22: "NE_I", 0x23: "EQ_I", 0x24: "LT_I", 0x25: "LE_I",
    0x26: "GT_I", 0x27: "GE_I", 0x28: "NE_F", 0x29: "EQ_F",
    0x2A: "LT_F", 0x2B: "LE_F", 0x2C: "GT_F", 0x2D: "GE_F",
    0x32: "RANDOM", 0x33: "TO_INT", 0x37: "NOP", 0x38: "DEBUG",
}
VM_U16_OPERAND = {
    0x06: "POP_WORDS", 0x07: "RESERVE_WORDS", 0x2E: "JMP_IF",
    0x2F: "JMP_IF_NOT", 0x30: "JMP", 0x31: "SET_FLAGS",
    0x34: "ADDRESS", 0x3A: "LOAD", 0x3B: "STORE", 0x3C: "LOAD_INDEXED",
    0x3D: "STORE_INDEXED",
}
VM_U32_OPERAND = {0x0C: "PUSH", 0x35: "SET_GLOBAL", 0x36: "MARK_36",
                  0x39: "NATIVE", 0x3F: "MARK_3F"}
VM_PAIR_OPERAND = {
    0x01: "CALL", 0x02: "CALL_METHOD", 0x03: "CALL_VIRTUAL",
    0x04: "CALL_BOUND", 0x05: "CALL_BOUND_VIRTUAL", 0x09: "YIELD",
    0x0A: "COPY_TO", 0x0B: "COPY_FROM", 0x0D: "COPY_INDIRECT_TO",
    0x0E: "COPY_INDIRECT_FROM", 0x3E: "CALL_NATIVE",
}


def disassemble_evt(bytecode, bytecode_offset=0, string_table=None):
    """Disassemble stack VM bytecode using the opcode sizes from the game."""
    lines = []
    pos = 0
    while pos < len(bytecode):
        raw = bytecode[pos]
        opcode, bank = raw >> 2, raw & 3
        offset = bytecode_offset + pos
        size = 1
        args = ""
        if opcode in VM_ZERO_OPERAND:
            mnemonic = VM_ZERO_OPERAND[opcode]
        elif opcode in VM_U16_OPERAND:
            mnemonic, size = VM_U16_OPERAND[opcode], 3
            if pos + size <= len(bytecode):
                value = struct.unpack_from("<h", bytecode, pos + 1)[0]
                args = f"{value} (0x{value & 0xFFFF:04X})"
                if opcode in (0x2E, 0x2F, 0x30):
                    args += f" -> 0x{offset + value:08X}"
        elif opcode in VM_U32_OPERAND:
            mnemonic, size = VM_U32_OPERAND[opcode], 5
            if pos + size <= len(bytecode):
                value = struct.unpack_from("<I", bytecode, pos + 1)[0]
                args = f"0x{value:08X}"
                if opcode == 0x0C:
                    args += f" ({struct.unpack_from('<i', bytecode, pos + 1)[0]})"
        elif opcode in VM_PAIR_OPERAND:
            mnemonic, size = VM_PAIR_OPERAND[opcode], 5
            if pos + size <= len(bytecode):
                first, second = struct.unpack_from("<Hh", bytecode, pos + 1)
                args = f"0x{first:04X}, {second}"
        else:
            mnemonic = f"UNKNOWN_{opcode:02X}"
        if bank:
            args = (args + ", " if args else "") + f"bank={bank}"
        raw_bytes = bytecode[pos:min(pos + size, len(bytecode))].hex(" ")
        if pos + size > len(bytecode):
            lines.append((offset, "TRUNCATED", raw_bytes))
            break
        lines.append((offset, mnemonic, args + (" ; " if args else "") + raw_bytes))
        pos += size
    return lines


def decompile_evt(bytecode, bytecode_offset=0):
    """Produce readable stack-machine pseudocode, preserving branch targets."""
    expressions = []
    result = []
    for offset, mnemonic, args in disassemble_evt(bytecode, bytecode_offset):
        if mnemonic == "PUSH":
            expressions.append(args.split()[0])
            result.append(f"0x{offset:08X}: push {expressions[-1]}")
        elif mnemonic in ("ADD_I", "SUB_I", "MUL_I", "DIV_I", "MOD_I", "ADD_F",
                          "SUB_F", "MUL_F", "DIV_F", "EQ_I", "NE_I", "LT_I",
                          "LE_I", "GT_I", "GE_I", "EQ_F", "NE_F", "LT_F",
                          "LE_F", "GT_F", "GE_F", "AND", "OR") and len(expressions) >= 2:
            right, left = expressions.pop(), expressions.pop()
            symbols = {"ADD_I": "+", "SUB_I": "-", "MUL_I": "*", "DIV_I": "/",
                       "MOD_I": "%", "ADD_F": "+", "SUB_F": "-", "MUL_F": "*",
                       "DIV_F": "/", "EQ_I": "==", "NE_I": "!=", "LT_I": "<",
                       "LE_I": "<=", "GT_I": ">", "GE_I": ">=", "EQ_F": "==",
                       "NE_F": "!=", "LT_F": "<", "LE_F": "<=", "GT_F": ">",
                       "GE_F": ">=", "AND": "&&", "OR": "||"}
            expressions.append(f"({left} {symbols[mnemonic]} {right})")
            result.append(f"0x{offset:08X}: push {expressions[-1]}")
        elif mnemonic.startswith("JMP"):
            result.append(f"0x{offset:08X}: {mnemonic.lower()} {args}")
        elif mnemonic == "RETURN":
            result.append(f"0x{offset:08X}: return")
        else:
            result.append(f"0x{offset:08X}: {mnemonic.lower()} {args}")
    return "\n".join(result)


# ─── ADAT Parser ────────────────────────────────────────────────────────────────

def parse_adat(content, res_index):
    """Parse an ADAT resource and return a structured dict."""
    if len(content) < 40:
        return None

    result = {"resource_index": res_index}
    magic = content[0:4]
    result["magic"] = magic.decode("ascii", "replace")

    if magic != b"adat":
        return None

    result["version"] = struct.unpack_from("<I", content, 4)[0]
    result["total_size"] = struct.unpack_from("<I", content, 8)[0]
    result["zero1"] = struct.unpack_from("<I", content, 12)[0]
    result["flags"] = struct.unpack_from("<I", content, 16)[0]
    result["body_size"] = struct.unpack_from("<I", content, 20)[0]
    result["zero2"] = struct.unpack_from("<I", content, 24)[0]
    result["count"] = struct.unpack_from("<I", content, 28)[0]
    result["zeros"] = [struct.unpack_from("<I", content, 32 + i * 4)[0] for i in range(3)]

    # Try to extract string references from the body
    body = content[40:]
    strings = []
    for m in re.finditer(rb"([\x20-\x7e]{4,})\x00", body):
        strings.append(m.group(1).decode("ascii", "replace"))
    result["body_strings"] = strings[:20]  # first 20 for brevity

    return result


# ─── Main ───────────────────────────────────────────────────────────────────────

def main():
    print("=" * 70)
    print("Eragon BrCamp.wad Script Parser")
    print("=" * 70)

    # Read WAD
    wad_path = sys.argv[1] if len(sys.argv) > 1 else WAD_PATH
    print("\n[1] Reading WAD...")
    wad_data, wad_info, resources = read_wad(wad_path)
    print(f"  Version: {wad_info['version']}")
    print(f"  Total size: {wad_info['total_size']:,} bytes")
    print(f"  Resources: {wad_info['num_files']}")

    # Classify resources
    type_counts = defaultdict(int)
    for res in resources:
        if res:
            rt = classify_resource(res)
            type_counts[rt] += 1
    print("\n  Resource types:")
    for rt, cnt in sorted(type_counts.items(), key=lambda x: -x[1]):
        print(f"    {rt}: {cnt}")

    # Find SCT resource (magic b"SCT\x00")
    sct_res = None
    for res in resources:
        if res and res["magic"] == b"SCT\x00":
            sct_res = res
            break
    if not sct_res:
        print("  ERROR: No SCT resource found!")
        return
    print(f"\n  SCT resource: index={sct_res['index']}, offset=0x{sct_res['data_offset']:X}, size={sct_res['size']:,}")

    # Parse SCT
    print("\n[2] Parsing SCT...")
    sct_parser = SCTParser(sct_res["content"])
    h = sct_parser.header
    print(f"  SCT version: {h['version']}")
    print(f"  SCT header size: {h['header_size']}")
    print(f"  Section offsets: {['0x%X' % o for o in h['section_offsets']]}")
    print(f"  OBJ records: {len(sct_parser.obj_records)}")
    print(f"  NTV entries: {len(sct_parser.ntv_entries)}")
    print(f"  STE blocks: {len(sct_parser.ste_blocks)}")
    print(f"  EVT blocks: {len(sct_parser.evt_blocks)}")
    print(f"  Strings found: {len(sct_parser.str_entries)}")

    # Type class distribution
    print("\n  OBJ type class distribution:")
    for tc, recs in sorted(sct_parser.obj_by_type.items(), key=lambda x: -len(x[1])):
        with_pos = sum(1 for r in recs if r["position"])
        print(f"    0x{tc:08X}: {len(recs)} records ({with_pos} with position)")

    # Count named vs unnamed
    named = sum(1 for r in sct_parser.obj_records if r["name"])
    print(f"\n  OBJ records with name: {named}/{len(sct_parser.obj_records)}")

    # ─── Write OBJ Transcript ───────────────────────────────────────────────
    print("\n[3] Writing OBJ transcript...")
    obj_path = os.path.join(OUT_DIR, "brcamp_obj_transcript.txt")
    with open(obj_path, "w", encoding="utf-8") as f:
        f.write("=" * 70 + "\n")
        f.write("Eragon BrCamp.wad - OBJ Records\n")
        f.write("=" * 70 + "\n\n")
        f.write(f"Total OBJ records: {len(sct_parser.obj_records)}\n")
        f.write(f"Type classes: {len(sct_parser.obj_by_type)}\n\n")

        for tc, recs in sorted(sct_parser.obj_by_type.items(), key=lambda x: -len(x[1])):
            f.write("-" * 70 + "\n")
            f.write(f"Type 0x{tc:08X} ({len(recs)} records)\n")
            f.write("-" * 70 + "\n")
            for rec in recs[:10]:  # first 10 of each type
                f.write(f"\n  SCT+0x{rec['sct_offset']:06X}  guid={rec['guid']}  size={rec['raw_size']}\n")
                if rec["name"]:
                    f.write(f"    name: {rec['name']}\n")
                if rec["semantics"] and rec["semantics"] != "unknown":
                    f.write(f"    type: {rec['semantics']}\n")
                if rec["position"]:
                    p = rec["position"]
                    f.write(f"    pos:  ({p['x']:.3f}, {p['y']:.3f}, {p['z']:.3f})\n")
                if rec["rotation"]:
                    r = rec["rotation"]
                    f.write(f"    rot:  yaw={r['yaw_deg']:.2f} deg ({r['yaw_rad']:.4f} rad)\n")
                if rec["extra_fields"]:
                    f.write(f"    extra: {rec['extra_fields']}\n")
                f.write(f"    f14=0x{rec['f14']:08X}  f18=0x{rec['f18']:08X}  f1C=0x{rec['f1C']:08X}\n")
            if len(recs) > 10:
                f.write(f"\n  ... and {len(recs) - 10} more records of this type\n")
            f.write("\n")

    print(f"  Written to {obj_path}")

    # ─── Write EVT Transcript ───────────────────────────────────────────────
    print("\n[4] Writing EVT transcript...")
    evt_path = os.path.join(OUT_DIR, "brcamp_evt_transcript.txt")
    with open(evt_path, "w", encoding="utf-8") as f:
        f.write("=" * 70 + "\n")
        f.write("Eragon BrCamp.wad - EVT Script Blocks\n")
        f.write("=" * 70 + "\n\n")
        f.write(f"Total EVT blocks: {len(sct_parser.evt_blocks)}\n")
        f.write(f"Total STE blocks: {len(sct_parser.ste_blocks)}\n\n")

        for i, evt in enumerate(sct_parser.evt_blocks[:50]):
            f.write("-" * 70 + "\n")
            f.write(f"EVT[{i}] @SCT+0x{evt['offset']:06X}  id=0x{evt['id']:08X}  bytecode_size={len(evt['bytecode'])}\n")
            f.write("-" * 70 + "\n")

            lines = disassemble_evt(evt["bytecode"], evt["bytecode_offset"], sct_parser.f1_to_name)
            for line_off, mnemonic, args in lines:
                f.write(f"  0x{line_off:06X}: {mnemonic:8s} {args}\n")
            f.write("\n")

        if len(sct_parser.evt_blocks) > 50:
            f.write(f"... and {len(sct_parser.evt_blocks) - 50} more EVT blocks\n")

    print(f"  Written to {evt_path}")

    # ─── Write ADAT Transcript ──────────────────────────────────────────────
    print("\n[5] Writing ADAT transcript...")
    adat_path = os.path.join(OUT_DIR, "brcamp_adat_transcript.txt")
    adat_resources = [(i, res) for i, res in enumerate(resources)
                      if res and classify_resource(res) == "ADAT_ANIM"]
    with open(adat_path, "w", encoding="utf-8") as f:
        f.write("=" * 70 + "\n")
        f.write("Eragon BrCamp.wad - ADAT Resources\n")
        f.write("=" * 70 + "\n\n")
        f.write(f"Total ADAT resources: {len(adat_resources)}\n\n")

        for idx, res in adat_resources[:30]:
            adat = parse_adat(res["content"], idx)
            if adat:
                f.write("-" * 70 + "\n")
                f.write(f"ADAT[{idx}] @WAD+0x{res['data_offset']:08X}  size={res['size']:,}\n")
                f.write(f"  version={adat['version']}  flags=0x{adat['flags']:08X}\n")
                f.write(f"  body_size={adat['body_size']}  count={adat['count']}\n")
                if adat["body_strings"]:
                    f.write(f"  body_strings: {adat['body_strings'][:5]}\n")
                f.write("\n")

        if len(adat_resources) > 30:
            f.write(f"... and {len(adat_resources) - 30} more ADAT resources\n")

    print(f"  Written to {adat_path}")

    # ─── Write Summary JSON ──────────────────────────────────────────────────
    print("\n[6] Writing summary JSON...")
    summary = {
        "wad": wad_info,
        "resource_types": dict(type_counts),
        "sct": {
            "version": h["version"],
            "header_size": h["header_size"],
            "section_offsets": h["section_offsets"],
        },
        "obj": {
            "total": len(sct_parser.obj_records),
            "by_type": {f"0x{tc:08X}": len(recs)
                        for tc, recs in sct_parser.obj_by_type.items()},
            "named": named,
            "records": [
                {
                    "sct_offset": r["sct_offset"],
                    "guid": r["guid"],
                    "typeclass": f"0x{r['typeclass']:08X}",
                    "semantics": r["semantics"],
                    "size": r["raw_size"],
                    "name": r["name"],
                    "position": r["position"],
                    "rotation": r["rotation"],
                    "f14": f"0x{r['f14']:08X}",
                    "f18": f"0x{r['f18']:08X}",
                    "f1C": f"0x{r['f1C']:08X}",
                    "extra": r["extra_fields"] if r["extra_fields"] else None,
                }
                for r in sct_parser.obj_records[:200]  # first 200 for JSON
            ],
        },
        "ntv": {
            "count": len(sct_parser.ntv_entries),
            "entries": [
                {"index": e["index"], "offset": e["offset"],
                 "val0": f"0x{e['val0']:08X}", "val1": f"0x{e['val1']:08X}",
                 "val2": f"0x{e['val2']:08X}"}
                for e in sct_parser.ntv_entries
            ],
        },
        "evt": {
            "total": len(sct_parser.evt_blocks),
            "unique_ids": len(set(e["id"] for e in sct_parser.evt_blocks)),
        },
        "ste": {"total": len(sct_parser.ste_blocks)},
        "strings": {
            "total": len(sct_parser.str_entries),
            "sample": [(e["f1"], e["name"]) for e in sct_parser.str_entries[:50]],
        },
        "adat_count": len(adat_resources),
    }

    json_path = os.path.join(OUT_DIR, "brcamp_summary.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    print(f"  Written to {json_path}")

    # ─── Write Unity-ready transform CSV ────────────────────────────────────
    print("\n[7] Writing Unity transform CSV...")
    csv_path = os.path.join(OUT_DIR, "brcamp_objects.csv")
    with open(csv_path, "w", encoding="utf-8") as f:
        f.write("index,name,semantics,typeclass,pos_x,pos_y,pos_z,yaw_deg,size,guid,spline_points\n")
        for i, r in enumerate(sct_parser.obj_records):
            p = r["position"] or {"x": "", "y": "", "z": ""}
            yaw = ""
            if r["rotation"]:
                yaw = f"{r['rotation']['yaw_deg']:.4f}"
            name = (r["name"] or "").replace(',', ' ').replace('"', "'")
            spline = ""
            pts = r["extra_fields"].get("spline_points")
            if pts:
                spline = "; ".join(f"{pt['x']:.3f},{pt['y']:.3f},{pt['z']:.3f}" for pt in pts)
            f.write(f"{i},{name},{r['semantics']},0x{r['typeclass']:08X},"
                    f"{p['x']},{p['y']},{p['z']},{yaw},{r['raw_size']},{r['guid']},\"{spline}\"\n")
    print(f"  Written to {csv_path}")

    print("\n" + "=" * 70)
    print("Done!")
    print("=" * 70)


if __name__ == "__main__":
    main()
