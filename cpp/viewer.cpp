#include <windows.h>
#include <windowsx.h>
#include <commctrl.h>
#include <commdlg.h>
#include <d3d9.h>
#include <GL/gl.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <memory>
#include <stdexcept>
#include <string>
#include <unordered_set>
#include <unordered_map>
#include <utility>
#include <vector>

#pragma comment(lib, "d3d9")
#pragma comment(lib, "comctl32")

using Bytes = std::vector<uint8_t>;

static uint32_t u32(const Bytes& b, size_t o) {
    if (o + 4 > b.size()) throw std::runtime_error("Unexpected end of resource");
    uint32_t v; std::memcpy(&v, b.data() + o, 4); return v;
}
static uint16_t u16(const Bytes& b, size_t o) {
    if (o + 2 > b.size()) throw std::runtime_error("Unexpected end of resource");
    uint16_t v; std::memcpy(&v, b.data() + o, 2); return v;
}
static float f32(const Bytes& b, size_t o) { uint32_t v = u32(b, o); float f; std::memcpy(&f, &v, 4); return f; }
static bool tag(const Bytes& b, size_t o, const char* s) { return o + 4 <= b.size() && std::memcmp(b.data() + o, s, 4) == 0; }
static Bytes readFile(const std::wstring& path) {
    std::ifstream f(path, std::ios::binary | std::ios::ate);
    if (!f) throw std::runtime_error("Cannot open file");
    auto n = f.tellg(); Bytes b(static_cast<size_t>(n)); f.seekg(0);
    if (n && !f.read(reinterpret_cast<char*>(b.data()), n)) throw std::runtime_error("Cannot read file");
    return b;
}
static std::wstring widen(const std::string& s) {
    int n = MultiByteToWideChar(CP_UTF8, 0, s.c_str(), -1, nullptr, 0);
    std::wstring w(n - 1, 0); MultiByteToWideChar(CP_UTF8, 0, s.c_str(), -1, w.data(), n); return w;
}
static std::wstring baseName(const std::wstring& p) { size_t n = p.find_last_of(L"\\/"); return n == std::wstring::npos ? p : p.substr(n + 1); }
static std::wstring extension(const std::wstring& p) {
    size_t n = p.find_last_of(L'.'); std::wstring e = n == std::wstring::npos ? L"" : p.substr(n);
    std::transform(e.begin(), e.end(), e.begin(), towlower); return e;
}

struct Model;
struct Resource {
    std::wstring name, kind = L"binary";
    Bytes data;
    size_t offset = 0;
    std::vector<std::unique_ptr<Resource>> children;
    std::shared_ptr<Model> model;
    size_t ddsOffset = 0;
    float duration = 0;
    uint32_t tracks = 0;
};
struct Vertex { float p[3], n[3], uv[2]; uint8_t joint[4]; float weight[4]; };
struct Mesh {
    bool visible = true;
    int levelTexture = -1;
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    std::vector<std::vector<std::array<float, 3>>> frames;
};
struct Bone { int parent = -1; float matrix[16]{}; };
struct Model {
    std::wstring name;
    std::vector<Mesh> meshes;
    std::vector<Bone> bones;
    Bytes texture;
    Bytes secondaryTexture;
    int secondaryFrom = -1;
    std::vector<Bytes> levelTextures;
    size_t animationFrames = 0;
    float center[3]{};
    float extent = 1;
};

static std::vector<std::unique_ptr<Resource>> animationClips(const Bytes& b) {
    std::vector<std::unique_ptr<Resource>> out;
    for (size_t p = 0; p + 0x70 < b.size(); ++p) if (tag(b, p, "anim")) {
        if (u32(b, p + 4) != 8) continue;
        uint32_t size = u32(b, p + 0x1c);
        if (size < 0xb0 || p + size > b.size()) continue;
        char name[49]{};
        std::memcpy(name, b.data() + p + 0x6c, 48);
        if (!name[0]) continue;
        auto r = std::make_unique<Resource>(); r->name = widen(name); r->kind = L"animation";
        r->data.assign(b.begin() + p, b.begin() + p + size);
        r->duration = u32(b, p + 8) / 1000.0f; r->tracks = u32(b, p + 0x2c);
        out.push_back(std::move(r)); p += size - 1;
    }
    return out;
}

static void trianglesFromStrip(const Bytes& b, size_t offset, uint32_t count, std::vector<uint32_t>& out) {
    for (uint32_t i = 2; i < count; ++i) {
        uint32_t a = u16(b, offset + (i - 2) * 2), c = u16(b, offset + (i - 1) * 2), d = u16(b, offset + i * 2);
        if (a == c || c == d || a == d) continue;
        if (i % 2 == 0) { out.insert(out.end(), {a, c, d}); }
        else { out.insert(out.end(), {a, d, c}); }
    }
}

static void selectDetailedLODs(Model& model) {
    struct Bounds{float lo[3],hi[3];};std::vector<Bounds>bounds;
    for(auto&mesh:model.meshes){Bounds b{{1e30f,1e30f,1e30f},{-1e30f,-1e30f,-1e30f}};for(auto&v:mesh.vertices)for(int k=0;k<3;++k){b.lo[k]=std::min(b.lo[k],v.p[k]);b.hi[k]=std::max(b.hi[k],v.p[k]);}bounds.push_back(b);}
    for(size_t i=0;i<model.meshes.size();++i)for(size_t j=i+1;j<model.meshes.size();++j){bool similar=true;for(int k=0;k<3;++k){float ai=bounds[i].hi[k]-bounds[i].lo[k],aj=bounds[j].hi[k]-bounds[j].lo[k],ci=(bounds[i].hi[k]+bounds[i].lo[k])/2,cj=(bounds[j].hi[k]+bounds[j].lo[k])/2;if(std::abs(ci-cj)>std::max(ai,aj)*0.12f||std::min(ai,aj)<std::max(ai,aj)*0.55f)similar=false;}if(similar){if(model.meshes[i].vertices.size()>=model.meshes[j].vertices.size())model.meshes[j].visible=false;else model.meshes[i].visible=false;}}
}

static std::shared_ptr<Model> parseNM40(const Bytes& b, const Bytes* texture, const Bytes* aniz, const std::wstring& name) {
    auto m = std::make_shared<Model>(); m->name = name;
    if (texture) m->texture = *texture;
    Mesh* lastFull = nullptr;
    for (size_t p = 0; p + 28 < b.size(); ++p) if (tag(b, p, "PCRD") && u32(b, p + 4) == 2) {
        uint32_t stride = u32(b, p + 8), ni = u32(b, p + 12), nv = u32(b, p + 16), io = u32(b, p + 20), vo = u32(b, p + 24);
        if ((stride != 52 && stride != 12) || !nv || !ni || nv > 200000 || ni > 1000000) continue;
        if (io + uint64_t(ni) * 2 > b.size() || vo + uint64_t(nv) * stride > b.size()) continue;
        bool validHeader=true;for(size_t q=p+28;q<p+48;q+=4)if(u32(b,q)!=0){validHeader=false;break;}if(!validHeader)continue;
        for(uint32_t i=0;i<ni;++i)if(u16(b,io+i*2)>=nv){validHeader=false;break;}if(!validHeader)continue;
        if (stride == 52) {
            Mesh mesh; mesh.vertices.resize(nv);
            for (uint32_t i = 0; i < nv; ++i) {
                size_t q = vo + uint64_t(i) * 52; auto& v = mesh.vertices[i];
                for (int k = 0; k < 3; ++k) { v.p[k] = f32(b, q + k * 4); v.n[k] = f32(b, q + 12 + k * 4); }
                v.uv[0] = f32(b, q + 24); v.uv[1] = f32(b, q + 32); // replaced below
                v.uv[1] = f32(b, q + 28);
                std::memcpy(v.joint, b.data() + q + 32, 4);
                for (int k = 0; k < 4; ++k) v.weight[k] = f32(b, q + 36 + k * 4);
            }
            mesh.indices.resize(ni);for(uint32_t i=0;i<ni;++i)mesh.indices[i]=u16(b,io+i*2);m->meshes.push_back(std::move(mesh));
            lastFull = &m->meshes.back();
        } else if (lastFull) {
            lastFull->frames.emplace_back(nv);
            for (uint32_t i = 0; i < nv; ++i) for (int k = 0; k < 3; ++k)
                lastFull->frames.back()[i][k] = f32(b, vo + uint64_t(i) * 12 + k * 4);
            m->animationFrames++;
        }
        p += 27;
    }
    if (aniz && aniz->size() > 0x40) {
        size_t h = u32(*aniz, 0x0c);
        if (h + 28 < aniz->size() && tag(*aniz, h, "hier")) {
            uint32_t count = u32(*aniz, h + 8), bind = u32(*aniz, h + 12), parents = u32(*aniz, h + 16);
            if (count < 512 && h + bind + uint64_t(count) * 192 <= aniz->size() && h + parents + count <= aniz->size()) {
                for (uint32_t i = 0; i < count; ++i) {
                    Bone bone; bone.parent = static_cast<int>((*aniz)[h + parents + i]) - 1;
                    for (int k = 0; k < 16; ++k) bone.matrix[k] = f32(*aniz, h + bind + i * 192 + k * 4);
                    m->bones.push_back(bone);
                }
            }
        }
    }
    selectDetailedLODs(*m);
    return m;
}

static void computeNormals(Mesh& mesh) {
    for (auto& v : mesh.vertices) v.n[0] = v.n[1] = v.n[2] = 0;
    for (size_t i = 0; i + 2 < mesh.indices.size(); i += 3) {
        auto& a = mesh.vertices[mesh.indices[i]].p; auto& b = mesh.vertices[mesh.indices[i + 1]].p; auto& c = mesh.vertices[mesh.indices[i + 2]].p;
        float u[3] = {b[0]-a[0],b[1]-a[1],b[2]-a[2]}, v[3] = {c[0]-a[0],c[1]-a[1],c[2]-a[2]};
        float n[3] = {u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]};
        for (int j = 0; j < 3; ++j) for (int k = 0; k < 3; ++k) mesh.vertices[mesh.indices[i+j]].n[k] += n[k];
    }
    for (auto& v : mesh.vertices) {
        float l = std::sqrt(v.n[0]*v.n[0]+v.n[1]*v.n[1]+v.n[2]*v.n[2]);
        if (l > 1e-8f) for (float& x : v.n) x /= l; else { v.n[0]=v.n[1]=0; v.n[2]=1; }
    }
}

static std::shared_ptr<Model> parsePCW(const Bytes& b) {
    auto m = std::make_shared<Model>(); m->name = L"Мир PCW";
    for (size_t p = 0; p + 28 < b.size(); ++p) if (tag(b, p, "PCRD") && u32(b, p + 4) == 2 && u32(b, p + 8) == 24) {
        uint32_t ni=u32(b,p+12),nv=u32(b,p+16),io=u32(b,p+20),vo=u32(b,p+24);
        if (!nv||!ni||nv>200000||ni>1000000||io+uint64_t(ni)*2>b.size()||vo+uint64_t(nv)*24>b.size()) continue;
        Mesh mesh; mesh.vertices.resize(nv); bool valid=true;
        for(uint32_t i=0;i<nv;++i){size_t q=vo+uint64_t(i)*24;auto& v=mesh.vertices[i];
            for(int k=0;k<3;++k){v.p[k]=f32(b,q+k*4);if(!std::isfinite(v.p[k])||std::abs(v.p[k])>1e7f)valid=false;}
            v.uv[0]=f32(b,q+16);v.uv[1]=f32(b,q+20);
        }
        if(!valid)continue; trianglesFromStrip(b,io,ni,mesh.indices);computeNormals(mesh);m->meshes.push_back(std::move(mesh));p+=27;
    }
    return m;
}

static std::vector<std::unique_ptr<Resource>> parseWad(const Bytes& b) {
    if (b.size()<0x28||std::memcmp(b.data(),"wad\0pc\0\0",8))throw std::runtime_error("Not an Eragon WAD");
    std::vector<std::unique_ptr<Resource>> out;std::unordered_set<uint32_t>seen;uint32_t count=u32(b,0x1c);
    for(uint32_t i=0;i<count;++i){uint32_t d=u32(b,0x28+i*8),id=u32(b,0x2c+i*8),size=u32(b,d+4),off=u32(b,d+8);
        if(!size||off+uint64_t(size)>b.size()||!seen.insert(off).second)continue;
        auto r=std::make_unique<Resource>();r->offset=off;r->data.assign(b.begin()+off,b.begin()+off+size);
        wchar_t name[64];swprintf(name,64,L"%04u ",id);r->name=name;
        if(tag(r->data,0,"NM40")){r->kind=L"model";r->name+=L"NM40 — 3D";}
        else if(tag(r->data,0,"aniz")){r->kind=L"animation_bank";r->name+=L"ANIZ";r->children=animationClips(r->data);}
        else if(tag(r->data,0,"PCIM")){r->kind=L"texture";r->name+=L"PCIM";r->ddsOffset=193;}
        else if(tag(r->data,0,"adat")){r->kind=L"script";r->name+=L"ADAT";}
        else if(tag(r->data,0,"SCT\0")){r->kind=L"sct";r->name+=L"SCT — скрипты";}
        else{r->name+=L"BINARY";}
        out.push_back(std::move(r));
    }
    std::sort(out.begin(),out.end(),[](const auto&a,const auto&b){return a->offset<b->offset;});
    for(size_t i=0;i<out.size();++i)if(out[i]->kind==L"model"){
        const Bytes*tex=nullptr;const Bytes*tex2=nullptr;const Bytes*aniz=nullptr;Resource*bank=nullptr;
        for(size_t j=i+1;j<out.size()&&out[j]->kind!=L"model";++j){
            if(!aniz&&out[j]->kind==L"animation_bank"){aniz=&out[j]->data;bank=out[j].get();}
            if(!tex&&out[j]->kind==L"texture")tex=&out[j]->data;else if(!tex2&&out[j]->kind==L"texture")tex2=&out[j]->data;
        }
        out[i]->model=parseNM40(out[i]->data,tex,aniz,out[i]->name);
        if(tex2){out[i]->model->secondaryTexture=*tex2;out[i]->model->secondaryFrom=3;}
        if(bank)out[i]->children=std::move(bank->children);
    }
    return out;
}

static std::vector<std::unique_ptr<Resource>> parsePcwResources(const Bytes& b) {
    std::vector<std::unique_ptr<Resource>>out;auto world=std::make_unique<Resource>();world->name=L"Мир PCW — 3D";world->kind=L"model";world->data=b;world->model=parsePCW(b);out.push_back(std::move(world));
    for(size_t p=0;p+20<b.size();++p)if(tag(b,p,"PCIM")&&u32(b,p+4)==1){uint32_t size=u32(b,p+12),off=u32(b,p+16);
        if(size>=128&&off+uint64_t(size)<=b.size()&&tag(b,off,"DDS ")){
            auto r=std::make_unique<Resource>();r->kind=L"texture";r->name=L"PCIM "+std::to_wstring(p);r->data.assign(b.begin()+p,b.begin()+off+size);r->ddsOffset=off-p;out.push_back(std::move(r));
        }}return out;
}

struct GpuVertex { float p[3], n[3], uv[2]; };
static constexpr DWORD gpuFvf = D3DFVF_XYZ | D3DFVF_NORMAL | D3DFVF_TEX1;
struct GpuMesh { IDirect3DVertexBuffer9* vb = nullptr; IDirect3DIndexBuffer9* ib = nullptr; UINT count = 0; std::vector<Vertex>* source = nullptr; };
struct QuadVertex { float x,y,z,rhw,u,v; };

static D3DMATRIX identityMatrix() { D3DMATRIX m{};m._11=m._22=m._33=m._44=1;return m; }
static D3DMATRIX lookAt(D3DVECTOR eye,D3DVECTOR at,D3DVECTOR up) {
    auto sub=[](D3DVECTOR a,D3DVECTOR b){return D3DVECTOR{a.x-b.x,a.y-b.y,a.z-b.z};};
    auto norm=[](D3DVECTOR a){float l=std::sqrt(a.x*a.x+a.y*a.y+a.z*a.z);return D3DVECTOR{a.x/l,a.y/l,a.z/l};};
    auto cross=[](D3DVECTOR a,D3DVECTOR b){return D3DVECTOR{a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x};};
    auto dot=[](D3DVECTOR a,D3DVECTOR b){return a.x*b.x+a.y*b.y+a.z*b.z;};
    D3DVECTOR z=norm(sub(eye,at)),x=norm(cross(up,z)),y=cross(z,x);D3DMATRIX m=identityMatrix();
    m._11=x.x;m._21=x.y;m._31=x.z;m._41=-dot(x,eye);m._12=y.x;m._22=y.y;m._32=y.z;m._42=-dot(y,eye);
    m._13=z.x;m._23=z.y;m._33=z.z;m._43=-dot(z,eye);return m;
}
static D3DMATRIX perspective(float fov,float aspect,float nearZ,float farZ) {
    D3DMATRIX m{};float h=1/std::tan(fov/2),w=h/aspect;m._11=w;m._22=h;m._33=farZ/(farZ-nearZ);m._34=1;m._43=-nearZ*farZ/(farZ-nearZ);return m;
}

class D3DRenderer {
public:
    ~D3DRenderer(){clearModel();if(texture_)texture_->Release();if(device_)device_->Release();if(d3d_)d3d_->Release();}
    bool init(HWND hwnd){hwnd_=hwnd;d3d_=Direct3DCreate9(D3D_SDK_VERSION);if(!d3d_)return false;
        D3DPRESENT_PARAMETERS p{};p.Windowed=true;p.SwapEffect=D3DSWAPEFFECT_DISCARD;p.hDeviceWindow=hwnd;
        p.EnableAutoDepthStencil=true;p.AutoDepthStencilFormat=D3DFMT_D16;p.PresentationInterval=D3DPRESENT_INTERVAL_IMMEDIATE;
        HRESULT hr=d3d_->CreateDevice(D3DADAPTER_DEFAULT,D3DDEVTYPE_HAL,hwnd,D3DCREATE_HARDWARE_VERTEXPROCESSING,&p,&device_);
        if(FAILED(hr))hr=d3d_->CreateDevice(D3DADAPTER_DEFAULT,D3DDEVTYPE_HAL,hwnd,D3DCREATE_SOFTWARE_VERTEXPROCESSING,&p,&device_);
        if(FAILED(hr))hr=d3d_->CreateDevice(D3DADAPTER_DEFAULT,D3DDEVTYPE_REF,hwnd,D3DCREATE_SOFTWARE_VERTEXPROCESSING,&p,&device_);
        return SUCCEEDED(hr);}
    void resize(){if(!device_)return;clearModel();if(texture_){texture_->Release();texture_=nullptr;}
        D3DPRESENT_PARAMETERS p{};p.Windowed=true;p.SwapEffect=D3DSWAPEFFECT_DISCARD;p.hDeviceWindow=hwnd_;p.EnableAutoDepthStencil=true;p.AutoDepthStencilFormat=D3DFMT_D16;p.PresentationInterval=D3DPRESENT_INTERVAL_IMMEDIATE;device_->Reset(&p);}
    void showTexture(const Bytes&data,size_t offset){clearModel();if(texture_){texture_->Release();texture_=nullptr;}textureOnly_=loadTexture(data,offset);}
    void setModel(std::shared_ptr<Model>m){clearModel();textureOnly_=false;model_=std::move(m);frame_=0;if(texture_){texture_->Release();texture_=nullptr;}if(!model_)return;
        if(!model_->texture.empty()){loadTexture(model_->texture,193);}
        float lo[3]={1e30f,1e30f,1e30f},hi[3]={-1e30f,-1e30f,-1e30f};
        for(auto& mesh:model_->meshes){GpuMesh g;g.source=&mesh.vertices;UINT nv=static_cast<UINT>(mesh.vertices.size());g.count=static_cast<UINT>(mesh.indices.size());
            if(FAILED(device_->CreateVertexBuffer(nv*sizeof(GpuVertex),D3DUSAGE_DYNAMIC,sizeof(GpuVertex)==0?0:gpuFvf,D3DPOOL_DEFAULT,&g.vb,nullptr)))continue;
            if(FAILED(device_->CreateIndexBuffer(static_cast<UINT>(mesh.indices.size()*4),0,D3DFMT_INDEX32,D3DPOOL_DEFAULT,&g.ib,nullptr))){g.vb->Release();continue;}
            GpuVertex*out=nullptr;if(FAILED(g.vb->Lock(0,0,reinterpret_cast<void**>(&out),D3DLOCK_DISCARD))||!out){g.vb->Release();g.ib->Release();continue;}for(UINT i=0;i<nv;++i){auto&v=mesh.vertices[i];std::memcpy(out[i].p,v.p,12);std::memcpy(out[i].n,v.n,12);std::memcpy(out[i].uv,v.uv,8);}g.vb->Unlock();
            void*idx=nullptr;if(FAILED(g.ib->Lock(0,0,&idx,0))||!idx){g.vb->Release();g.ib->Release();continue;}std::memcpy(idx,mesh.indices.data(),mesh.indices.size()*4);g.ib->Unlock();gpu_.push_back(g);
            for(auto&v:mesh.vertices)for(int k=0;k<3;++k){lo[k]=std::min(lo[k],v.p[k]);hi[k]=std::max(hi[k],v.p[k]);}
        }
        for(int k=0;k<3;++k)model_->center[k]=(lo[k]+hi[k])/2;model_->extent=std::max({hi[0]-lo[0],hi[1]-lo[1],hi[2]-lo[2],0.01f});resetCamera();
    }
    void resetCamera(){yaw_=0.8f;pitch_=0.45f;distance_=2.0f;}
    void rotate(float dx,float dy){yaw_+=dx*0.008f;pitch_=std::clamp(pitch_+dy*0.008f,-1.45f,1.45f);}
    void zoom(float amount){distance_=std::clamp(distance_*amount,0.1f,10.0f);}
    void setFrame(int f){frame_=f;if(!model_||model_->meshes.empty()||gpu_.empty())return;auto&mesh=model_->meshes.back();auto&g=gpu_.back();
        if(mesh.frames.empty())return;auto&positions=mesh.frames[static_cast<size_t>(f)%mesh.frames.size()];GpuVertex*out=nullptr;if(SUCCEEDED(g.vb->Lock(0,0,reinterpret_cast<void**>(&out),D3DLOCK_DISCARD))){for(size_t i=0;i<positions.size();++i){auto&v=(*g.source)[i];std::memcpy(out[i].p,positions[i].data(),12);std::memcpy(out[i].n,v.n,12);std::memcpy(out[i].uv,v.uv,8);}g.vb->Unlock();}}
    void render(bool wireframe,bool skeleton){if(!device_)return;device_->Clear(0,nullptr,D3DCLEAR_TARGET|D3DCLEAR_ZBUFFER,D3DCOLOR_XRGB(25,29,36),1,0);if(FAILED(device_->BeginScene()))return;
        device_->SetRenderState(D3DRS_LIGHTING,true);device_->SetRenderState(D3DRS_AMBIENT,D3DCOLOR_XRGB(85,85,85));device_->SetRenderState(D3DRS_ZENABLE,true);
        device_->SetRenderState(D3DRS_CULLMODE,D3DCULL_NONE);device_->SetRenderState(D3DRS_FILLMODE,wireframe?D3DFILL_WIREFRAME:D3DFILL_SOLID);
        D3DLIGHT9 light{};light.Type=D3DLIGHT_DIRECTIONAL;light.Diffuse={0.85f,0.85f,0.85f,1};light.Direction={-0.4f,-0.6f,-0.7f};device_->SetLight(0,&light);device_->LightEnable(0,true);
        D3DMATERIAL9 mat{};mat.Diffuse={1,1,1,1};mat.Ambient={1,1,1,1};device_->SetMaterial(&mat);D3DMATRIX world=identityMatrix();device_->SetTransform(D3DTS_WORLD,&world);
        if(textureOnly_&&texture_){RECT rc;GetClientRect(hwnd_,&rc);float w=static_cast<float>(rc.right),h=static_cast<float>(rc.bottom);D3DSURFACE_DESC desc;texture_->GetLevelDesc(0,&desc);float scale=std::min(w/desc.Width,h/desc.Height)*0.9f,tw=desc.Width*scale,th=desc.Height*scale,x=(w-tw)/2,y=(h-th)/2;
            QuadVertex q[6]={{x,y,0,1,0,0},{x+tw,y,0,1,1,0},{x,y+th,0,1,0,1},{x+tw,y,0,1,1,0},{x+tw,y+th,0,1,1,1},{x,y+th,0,1,0,1}};
            device_->SetRenderState(D3DRS_LIGHTING,false);device_->SetTexture(0,texture_);device_->SetFVF(D3DFVF_XYZRHW|D3DFVF_TEX1);device_->DrawPrimitiveUP(D3DPT_TRIANGLELIST,2,q,sizeof(QuadVertex));
        }else if(model_){float extent=model_->extent*distance_,cp=std::cos(pitch_),cx=model_->center[0],cy=model_->center[1],cz=model_->center[2];
            D3DVECTOR eye{cx+extent*cp*std::cos(yaw_),cy+extent*cp*std::sin(yaw_),cz+extent*std::sin(pitch_)},at{cx,cy,cz},up{0,0,1};
            RECT rc;GetClientRect(hwnd_,&rc);D3DMATRIX view=lookAt(eye,at,up),proj=perspective(0.8f,static_cast<float>(rc.right)/std::max(1L,rc.bottom),extent/1000,extent*20);
            device_->SetTransform(D3DTS_VIEW,&view);device_->SetTransform(D3DTS_PROJECTION,&proj);device_->SetFVF(gpuFvf);device_->SetTexture(0,texture_);
            device_->SetTextureStageState(0,D3DTSS_COLOROP,D3DTOP_MODULATE);device_->SetTextureStageState(0,D3DTSS_COLORARG1,D3DTA_TEXTURE);device_->SetTextureStageState(0,D3DTSS_COLORARG2,D3DTA_DIFFUSE);
            for(auto&g:gpu_){device_->SetStreamSource(0,g.vb,0,sizeof(GpuVertex));device_->SetIndices(g.ib);device_->DrawIndexedPrimitive(D3DPT_TRIANGLELIST,0,0,static_cast<UINT>(g.source->size()),0,g.count/3);}
            if(skeleton&&!model_->bones.empty()){device_->SetTexture(0,nullptr);device_->SetRenderState(D3DRS_LIGHTING,false);
                for(size_t i=0;i<model_->bones.size();++i){auto&b=model_->bones[i];if(b.parent<0)continue;GpuVertex line[2]{};
                    for(int k=0;k<3;++k){line[0].p[k]=b.matrix[12+k];line[1].p[k]=model_->bones[b.parent].matrix[12+k];}
                    device_->SetFVF(D3DFVF_XYZ);device_->DrawPrimitiveUP(D3DPT_LINELIST,1,line,sizeof(GpuVertex));}
            }
        }
        device_->EndScene();device_->Present(nullptr,nullptr,nullptr,nullptr);
    }
private:
    void clearModel(){for(auto&g:gpu_){if(g.vb)g.vb->Release();if(g.ib)g.ib->Release();}gpu_.clear();model_.reset();}
    bool loadTexture(const Bytes&pcim,size_t off){if(off+128>pcim.size()||!tag(pcim,off,"DDS "))return false;uint32_t w=u32(pcim,off+16),h=u32(pcim,off+12);D3DFORMAT fmt=D3DFMT_A8R8G8B8;size_t block=4;
        if(tag(pcim,off+84,"DXT1")){fmt=D3DFMT_DXT1;block=8;}else if(tag(pcim,off+84,"DXT3")){fmt=D3DFMT_DXT3;block=16;}else if(tag(pcim,off+84,"DXT5")){fmt=D3DFMT_DXT5;block=16;}
        if(FAILED(device_->CreateTexture(w,h,1,0,fmt,D3DPOOL_MANAGED,&texture_,nullptr)))return false;D3DLOCKED_RECT r;if(FAILED(texture_->LockRect(0,&r,nullptr,0)))return false;
        size_t src=off+128,pitch=fmt==D3DFMT_A8R8G8B8?w*4:((w+3)/4)*block,rows=fmt==D3DFMT_A8R8G8B8?h:(h+3)/4;
        for(size_t y=0;y<rows&&src+pitch<=pcim.size();++y,src+=pitch)std::memcpy(static_cast<uint8_t*>(r.pBits)+y*r.Pitch,pcim.data()+src,pitch);texture_->UnlockRect(0);return true;
    }
    HWND hwnd_=nullptr;IDirect3D9*d3d_=nullptr;IDirect3DDevice9*device_=nullptr;IDirect3DTexture9*texture_=nullptr;std::shared_ptr<Model>model_;std::vector<GpuMesh>gpu_;float yaw_=0,pitch_=0,distance_=2;int frame_=0;bool textureOnly_=false;
};

class OpenGLRenderer {
public:
    ~OpenGLRenderer(){if(texture_)glDeleteTextures(1,&texture_);if(texture2_)glDeleteTextures(1,&texture2_);if(!levelIds_.empty())glDeleteTextures(static_cast<GLsizei>(levelIds_.size()),levelIds_.data());if(dc_)ReleaseDC(hwnd_,dc_);}
    bool init(HWND hwnd){hwnd_=hwnd;dc_=GetDC(hwnd);if(!dc_)return false;PIXELFORMATDESCRIPTOR pfd{sizeof(pfd)};pfd.nVersion=1;pfd.dwFlags=PFD_DRAW_TO_WINDOW|PFD_SUPPORT_OPENGL|PFD_DOUBLEBUFFER;pfd.iPixelType=PFD_TYPE_RGBA;pfd.cColorBits=32;pfd.cDepthBits=24;
        int format=ChoosePixelFormat(dc_,&pfd);if(!format||!SetPixelFormat(dc_,format,&pfd))return false;context_=wglCreateContext(dc_);if(!context_||!wglMakeCurrent(dc_,context_))return false;
        glEnable(GL_DEPTH_TEST);glEnable(GL_NORMALIZE);glDisable(GL_CULL_FACE);glClearColor(25/255.0f,29/255.0f,36/255.0f,1);return true;}
    void resize(){if(!context_)return;wglMakeCurrent(dc_,context_);RECT rc;GetClientRect(hwnd_,&rc);glViewport(0,0,std::max(1L,rc.right),std::max(1L,rc.bottom));}
    void resetCamera(){yaw_=0.8f;pitch_=0.45f;distance_=2;}
    void rotate(float dx,float dy){yaw_+=dx*0.008f;pitch_=std::clamp(pitch_+dy*0.008f,-1.45f,1.45f);}
    void zoom(float amount){distance_=std::clamp(distance_*amount,0.1f,10.0f);}
    void setModel(std::shared_ptr<Model>m){model_=std::move(m);textureOnly_=false;frame_=0;if(texture_){glDeleteTextures(1,&texture_);texture_=0;}if(texture2_){glDeleteTextures(1,&texture2_);texture2_=0;}if(!levelIds_.empty()){glDeleteTextures(static_cast<GLsizei>(levelIds_.size()),levelIds_.data());levelIds_.clear();}if(!model_)return;
        if(!model_->texture.empty())loadTexture(model_->texture,193);
        if(!model_->secondaryTexture.empty()){GLuint primary=texture_;texture_=0;loadTexture(model_->secondaryTexture,193);texture2_=texture_;texture_=primary;}
        for(auto&bytes:model_->levelTextures){texture_=0;if(loadTexture(bytes,0))levelIds_.push_back(texture_);else levelIds_.push_back(0);}if(!levelIds_.empty())texture_=0;
        float lo[3]={1e30f,1e30f,1e30f},hi[3]={-1e30f,-1e30f,-1e30f};for(auto&mesh:model_->meshes)for(auto&v:mesh.vertices)for(int k=0;k<3;++k){lo[k]=std::min(lo[k],v.p[k]);hi[k]=std::max(hi[k],v.p[k]);}
        for(int k=0;k<3;++k)model_->center[k]=(lo[k]+hi[k])/2;model_->extent=std::max({hi[0]-lo[0],hi[1]-lo[1],hi[2]-lo[2],0.01f});resetCamera();}
    void showTexture(const Bytes&data,size_t offset){model_.reset();frame_=0;if(texture2_){glDeleteTextures(1,&texture2_);texture2_=0;}if(!levelIds_.empty()){glDeleteTextures(static_cast<GLsizei>(levelIds_.size()),levelIds_.data());levelIds_.clear();}textureOnly_=loadTexture(data,offset);}
    void setFrame(int frame){if(!model_||model_->meshes.empty())return;auto&mesh=model_->meshes.back();if(mesh.frames.empty())return;auto&positions=mesh.frames[static_cast<size_t>(frame)%mesh.frames.size()];for(size_t i=0;i<positions.size();++i)std::memcpy(mesh.vertices[i].p,positions[i].data(),12);frame_=frame;}
    void render(bool wireframe,bool skeleton){if(!context_)return;wglMakeCurrent(dc_,context_);resize();glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT);glEnable(GL_DEPTH_TEST);glPolygonMode(GL_FRONT_AND_BACK,wireframe?GL_LINE:GL_FILL);
        if(textureOnly_&&texture_){drawTexture();SwapBuffers(dc_);return;}
        if(model_){float extent=model_->extent*distance_,cp=std::cos(pitch_),cx=model_->center[0],cy=model_->center[1],cz=model_->center[2];RECT rc;GetClientRect(hwnd_,&rc);float aspect=static_cast<float>(rc.right)/std::max(1L,rc.bottom),nearZ=extent/1000,farZ=extent*20,top=nearZ*std::tan(0.4f),right=top*aspect;
            glMatrixMode(GL_PROJECTION);glLoadIdentity();glFrustum(-right,right,-top,top,nearZ,farZ);glMatrixMode(GL_MODELVIEW);glLoadIdentity();
            float ex=cx+extent*cp*std::cos(yaw_),ey=cy+extent*cp*std::sin(yaw_),ez=cz+extent*std::sin(pitch_);lookAt(ex,ey,ez,cx,cy,cz);
            glEnable(GL_LIGHTING);glEnable(GL_LIGHT0);glEnable(GL_COLOR_MATERIAL);glColorMaterial(GL_FRONT_AND_BACK,GL_AMBIENT_AND_DIFFUSE);float ambient[]={0.34f,0.34f,0.34f,1},diffuse[]={0.8f,0.8f,0.8f,1},direction[]={0.4f,0.6f,0.7f,0};glLightModelfv(GL_LIGHT_MODEL_AMBIENT,ambient);glLightfv(GL_LIGHT0,GL_DIFFUSE,diffuse);glLightfv(GL_LIGHT0,GL_POSITION,direction);
            glColor3f(1,1,1);if(texture_||!levelIds_.empty()){glEnable(GL_TEXTURE_2D);glBindTexture(GL_TEXTURE_2D,texture_);}else glDisable(GL_TEXTURE_2D);
            glEnableClientState(GL_VERTEX_ARRAY);glEnableClientState(GL_NORMAL_ARRAY);glEnableClientState(GL_TEXTURE_COORD_ARRAY);
            for(size_t meshIndex=0;meshIndex<model_->meshes.size();++meshIndex){auto&mesh=model_->meshes[meshIndex];if(!mesh.visible||mesh.indices.empty())continue;GLuint active=texture2_&&model_->secondaryFrom>=0&&static_cast<int>(meshIndex)>=model_->secondaryFrom?texture2_:texture_;if(mesh.levelTexture>=0&&static_cast<size_t>(mesh.levelTexture)<levelIds_.size())active=levelIds_[mesh.levelTexture];glBindTexture(GL_TEXTURE_2D,active);glVertexPointer(3,GL_FLOAT,sizeof(Vertex),mesh.vertices[0].p);glNormalPointer(GL_FLOAT,sizeof(Vertex),mesh.vertices[0].n);glTexCoordPointer(2,GL_FLOAT,sizeof(Vertex),mesh.vertices[0].uv);glDrawElements(GL_TRIANGLES,static_cast<GLsizei>(mesh.indices.size()),GL_UNSIGNED_INT,mesh.indices.data());}
            glDisableClientState(GL_VERTEX_ARRAY);glDisableClientState(GL_NORMAL_ARRAY);glDisableClientState(GL_TEXTURE_COORD_ARRAY);glDisable(GL_TEXTURE_2D);
            if(skeleton){glDisable(GL_LIGHTING);glColor3f(1,0.15f,0.15f);glBegin(GL_LINES);for(auto&b:model_->bones)if(b.parent>=0){for(int k=0;k<3;++k){glVertex3fv(b.matrix+12);glVertex3fv(model_->bones[b.parent].matrix+12);}}glEnd();}
        }
        glFlush();SwapBuffers(dc_);rendered_=true;}
    bool rendered()const{return rendered_;}
private:
    void lookAt(float ex,float ey,float ez,float cx,float cy,float cz){float zx=ex-cx,zy=ey-cy,zz=ez-cz,l=std::sqrt(zx*zx+zy*zy+zz*zz);zx/=l;zy/=l;zz/=l;float xx=-zy,xy=zx,xz=0;l=std::sqrt(xx*xx+xy*xy);if(l<1e-6f){xx=1;xy=0;l=1;}xx/=l;xy/=l;float yx=zy*xz-zz*xy,yy=zz*xx-zx*xz,yz=zx*xy-zy*xx;float m[16]={xx,yx,zx,0,xy,yy,zy,0,xz,yz,zz,0,0,0,0,1};glMultMatrixf(m);glTranslatef(-ex,-ey,-ez);}
    static uint16_t rgb565(const Bytes&b,size_t o){return static_cast<uint16_t>(b[o]|(b[o+1]<<8));}
    static void color565(uint16_t c,uint8_t*out){out[0]=((c>>11)&31)*255/31;out[1]=((c>>5)&63)*255/63;out[2]=(c&31)*255/31;out[3]=255;}
    bool loadTexture(const Bytes&pcim,size_t off){if(off+128>pcim.size()||!tag(pcim,off,"DDS "))return false;uint32_t w=u32(pcim,off+16),h=u32(pcim,off+12);if(!w||!h||w>8192||h>8192)return false;std::vector<uint8_t>rgba(static_cast<size_t>(w)*h*4);
        if(tag(pcim,off+84,"\0\0\0\0")){for(size_t i=0;i<static_cast<size_t>(w)*h&&off+128+i*4+3<pcim.size();++i){rgba[i*4]=pcim[off+130+i*4];rgba[i*4+1]=pcim[off+129+i*4];rgba[i*4+2]=pcim[off+128+i*4];rgba[i*4+3]=pcim[off+131+i*4];}}
        else{bool dxt1=tag(pcim,off+84,"DXT1"),dxt3=tag(pcim,off+84,"DXT3"),dxt5=tag(pcim,off+84,"DXT5");if(!dxt1&&!dxt3&&!dxt5)return false;size_t blockSize=dxt1?8:16;
            for(uint32_t by=0;by<(h+3)/4;++by)for(uint32_t bx=0;bx<(w+3)/4;++bx){size_t bo=off+128+(by*((w+3)/4)+bx)*blockSize;if(bo+blockSize>pcim.size())continue;size_t co=bo+(dxt1?0:8);uint8_t palette[4][4];color565(rgb565(pcim,co),palette[0]);color565(rgb565(pcim,co+2),palette[1]);uint16_t c0=rgb565(pcim,co),c1=rgb565(pcim,co+2);
                    for(int k=0;k<3;++k){if(!dxt1||c0>c1){palette[2][k]=(2*palette[0][k]+palette[1][k])/3;palette[3][k]=(palette[0][k]+2*palette[1][k])/3;}else{palette[2][k]=(palette[0][k]+palette[1][k])/2;palette[3][k]=0;}}palette[0][3]=palette[1][3]=palette[2][3]=255;palette[3][3]=(dxt1&&c0<=c1)?0:255;
                    uint32_t bits=u32(pcim,co+4);for(int py=0;py<4;++py)for(int px=0;px<4;++px){uint32_t x=bx*4+px,y=by*4+py;if(x>=w||y>=h)continue;int pi=py*4+px,index=(bits>>(pi*2))&3;uint8_t*out=rgba.data()+(static_cast<size_t>(y)*w+x)*4;std::memcpy(out,palette[index],4);
                        if(dxt3){size_t ai=pi/2;out[3]=((pcim[bo+ai]>>(pi%2*4))&15)*17;}else if(dxt5){uint8_t a0=pcim[bo],a1=pcim[bo+1],ap[8]={a0,a1};if(a0>a1)for(int k=1;k<7;++k)ap[k+1]=((7-k)*a0+k*a1)/7;else{for(int k=1;k<5;++k)ap[k+1]=((5-k)*a0+k*a1)/5;ap[6]=0;ap[7]=255;}uint64_t abits=0;for(int k=0;k<6;++k)abits|=static_cast<uint64_t>(pcim[bo+2+k])<<(8*k);out[3]=ap[(abits>>(pi*3))&7];}
                    }
                }}
        if(texture_)glDeleteTextures(1,&texture_);glGenTextures(1,&texture_);glBindTexture(GL_TEXTURE_2D,texture_);glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR);glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_REPEAT);glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_REPEAT);glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA,w,h,0,GL_RGBA,GL_UNSIGNED_BYTE,rgba.data());return true;}
    void drawTexture(){RECT rc;GetClientRect(hwnd_,&rc);glMatrixMode(GL_PROJECTION);glLoadIdentity();glOrtho(0,rc.right,rc.bottom,0,-1,1);glMatrixMode(GL_MODELVIEW);glLoadIdentity();glDisable(GL_LIGHTING);glDisable(GL_DEPTH_TEST);glEnable(GL_TEXTURE_2D);glBindTexture(GL_TEXTURE_2D,texture_);glColor3f(1,1,1);glBegin(GL_QUADS);glTexCoord2f(0,0);glVertex2f(0,0);glTexCoord2f(1,0);glVertex2f(rc.right,0);glTexCoord2f(1,1);glVertex2f(rc.right,rc.bottom);glTexCoord2f(0,1);glVertex2f(0,rc.bottom);glEnd();}
    HWND hwnd_=nullptr;HDC dc_=nullptr;HGLRC context_=nullptr;GLuint texture_=0,texture2_=0;std::shared_ptr<Model>model_;std::vector<GLuint>levelIds_;bool textureOnly_=false,rendered_=false;float yaw_=0,pitch_=0,distance_=2;int frame_=0;
};
using Renderer=OpenGLRenderer;

static const wchar_t* vmName(unsigned op){static const std::unordered_map<unsigned,const wchar_t*>n={{0,L"RETURN"},{1,L"CALL"},{2,L"CALL_METHOD"},{3,L"CALL_VIRTUAL"},{4,L"CALL_BOUND"},{5,L"CALL_BOUND_VIRTUAL"},{6,L"POP_WORDS"},{7,L"RESERVE_WORDS"},{8,L"LOAD_FRAME"},{9,L"YIELD"},{10,L"COPY_TO"},{11,L"COPY_FROM"},{12,L"PUSH"},{13,L"COPY_INDIRECT_TO"},{14,L"COPY_INDIRECT_FROM"},{15,L"ADD_I"},{16,L"SUB_I"},{17,L"MUL_I"},{18,L"DIV_I"},{19,L"MOD_I"},{20,L"NEG_I"},{21,L"INC_I"},{22,L"DEC_I"},{23,L"ADD_F"},{24,L"SUB_F"},{25,L"MUL_F"},{26,L"DIV_F"},{28,L"NEG_F"},{29,L"INC_F"},{30,L"DEC_F"},{31,L"NOT"},{32,L"AND"},{33,L"OR"},{34,L"NE_I"},{35,L"EQ_I"},{36,L"LT_I"},{37,L"LE_I"},{38,L"GT_I"},{39,L"GE_I"},{40,L"NE_F"},{41,L"EQ_F"},{42,L"LT_F"},{43,L"LE_F"},{44,L"GT_F"},{45,L"GE_F"},{46,L"JMP_IF"},{47,L"JMP_IF_NOT"},{48,L"JMP"},{49,L"SET_FLAGS"},{50,L"RANDOM"},{51,L"TO_INT"},{52,L"ADDRESS"},{53,L"SET_GLOBAL"},{54,L"MARK_36"},{55,L"NOP"},{56,L"DEBUG"},{57,L"NATIVE"},{58,L"LOAD"},{59,L"STORE"},{60,L"LOAD_INDEXED"},{61,L"STORE_INDEXED"},{62,L"CALL_NATIVE"},{63,L"MARK_3F"}};auto i=n.find(op);return i==n.end()?L"UNKNOWN":i->second;}
static std::wstring disassembleScript(const Bytes&data){std::wstring out=L"SCT / EVT — стековая VM игры\r\n";size_t shown=0;
    for(size_t p=0;p+12<data.size()&&shown<200;++p)if(tag(data,p,"EVT\0")){out+=L"\r\nEVT @0x"+std::to_wstring(p)+L"\r\n";size_t end=data.size();for(auto marker:{std::string("EVT\0"),std::string("OBJ\0"),std::string("NTV\0"),std::string("STE\0"),std::string("FNC\0")}){size_t q=std::search(data.begin()+p+12,data.end(),marker.begin(),marker.end())-data.begin();if(q<end)end=q;}size_t pos=p+12;int count=0;
            while(pos<end&&count++<80){unsigned raw=data[pos],op=raw>>2,bank=raw&3,size=1;wchar_t line[256];if(op<64&&((op>=1&&op<=5)||(op>=9&&op<=14)||(op>=46&&op<=48)||(op>=52&&op<=57)||(op>=59&&op<=63)))size=(op>=52&&op<=57)||op==12||op==53||op==54||op==57||op==63?5:((op>=46&&op<=48)||op==49||op==52||op==58||(op>=59&&op<=62)?3:5);if(pos+size>end)break;
                if(size==3&&pos+3<=end){int16_t v;std::memcpy(&v,data.data()+pos+1,2);swprintf(line,256,L"%08X  %-18s %d  bank=%u\r\n",static_cast<unsigned>(pos),vmName(op),v,bank);}else if(size==5&&pos+5<=end){uint32_t v=u32(data,pos+1);swprintf(line,256,L"%08X  %-18s 0x%08X  bank=%u\r\n",static_cast<unsigned>(pos),vmName(op),v,bank);}else swprintf(line,256,L"%08X  %-18s bank=%u\r\n",static_cast<unsigned>(pos),vmName(op),bank);out+=line;pos+=size;}
            shown++;p=end?end-1:end;
        }
    if(shown==0)out+=L"EVT-блоки не найдены";return out;}
static std::wstring hexPreview(const Bytes&data){std::wstring out;size_t limit=std::min<size_t>(data.size(),8192);for(size_t p=0;p<limit;p+=16){wchar_t line[128];swprintf(line,128,L"%08X  ",static_cast<unsigned>(p));out+=line;for(size_t i=0;i<16&&p+i<limit;++i){swprintf(line,128,L"%02X ",data[p+i]);out+=line;}out+=L"\r\n";}return out;}

class App {
public:
    bool init(HINSTANCE instance,int show,const std::wstring&initialPath=L""){instance_=instance;INITCOMMONCONTROLSEX icc{sizeof(icc),ICC_TREEVIEW_CLASSES|ICC_STANDARD_CLASSES};InitCommonControlsEx(&icc);
        WNDCLASSW wc{};wc.lpfnWndProc=windowProc;wc.hInstance=instance;wc.lpszClassName=L"EragonNativeViewer";wc.hCursor=LoadCursor(nullptr,IDC_ARROW);wc.hbrBackground=reinterpret_cast<HBRUSH>(COLOR_BTNFACE+1);if(!RegisterClassW(&wc))return false;
        hwnd_=CreateWindowExW(0,wc.lpszClassName,L"Eragon Resource Viewer — C++ / OpenGL",WS_OVERLAPPEDWINDOW,CW_USEDEFAULT,CW_USEDEFAULT,1280,800,nullptr,nullptr,instance,this);if(!hwnd_)return false;
        ShowWindow(hwnd_,show);UpdateWindow(hwnd_);SetTimer(hwnd_,1,16,nullptr);if(!initialPath.empty())open(initialPath);return true;
    }
    int run(){MSG msg;while(GetMessageW(&msg,nullptr,0,0)){TranslateMessage(&msg);DispatchMessageW(&msg);}if(smoke_)return rendererReady_&&renderer_.rendered()&&currentModel_?0:4;return static_cast<int>(msg.wParam);}
    void enableSmoke(){smoke_=true;SetTimer(hwnd_,2,6000,nullptr);}
private:
    static LRESULT CALLBACK windowProc(HWND hwnd,UINT msg,WPARAM wp,LPARAM lp){App*app=reinterpret_cast<App*>(GetWindowLongPtrW(hwnd,GWLP_USERDATA));
        if(msg==WM_NCCREATE){auto*cs=reinterpret_cast<CREATESTRUCTW*>(lp);app=static_cast<App*>(cs->lpCreateParams);SetWindowLongPtrW(hwnd,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(app));app->hwnd_=hwnd;}
        return app?app->proc(msg,wp,lp):DefWindowProcW(hwnd,msg,wp,lp);
    }
    LRESULT proc(UINT msg,WPARAM wp,LPARAM lp){switch(msg){
        case WM_CREATE:createControls();return 0;
        case WM_SIZE:layout();return 0;
        case WM_COMMAND:switch(LOWORD(wp)){case 100:openDialog();return 0;case 101:playing_=!playing_;return 0;case 102:case 103:return 0;}break;
        case WM_NOTIFY:if(reinterpret_cast<LPNMHDR>(lp)->idFrom==200&&reinterpret_cast<LPNMHDR>(lp)->code==TVN_SELCHANGED){selectItem(reinterpret_cast<LPNMTREEVIEWW>(lp)->itemNew.hItem);return 0;}break;
        case WM_TIMER:if(wp==2){PostMessageW(hwnd_,WM_CLOSE,0,0);return 0;}if(playing_&&currentModel_&&currentModel_->animationFrames&&GetTickCount64()-lastFrameTick_>=100){lastFrameTick_=GetTickCount64();frame_=(frame_+1)%currentModel_->animationFrames;renderer_.setFrame(frame_);}if(rendererReady_)renderer_.render(IsDlgButtonChecked(hwnd_,102)==BST_CHECKED,IsDlgButtonChecked(hwnd_,103)==BST_CHECKED);return 0;
        case WM_LBUTTONDOWN:drag_=true;lastX_=GET_X_LPARAM(lp);lastY_=GET_Y_LPARAM(lp);SetCapture(hwnd_);return 0;
        case WM_LBUTTONUP:drag_=false;ReleaseCapture();return 0;
        case WM_MOUSEMOVE:if(drag_){renderer_.rotate(static_cast<float>(GET_X_LPARAM(lp)-lastX_),static_cast<float>(GET_Y_LPARAM(lp)-lastY_));lastX_=GET_X_LPARAM(lp);lastY_=GET_Y_LPARAM(lp);}return 0;
        case WM_MOUSEWHEEL:renderer_.zoom(GET_WHEEL_DELTA_WPARAM(wp)>0?0.9f:1.1f);return 0;
        case WM_DESTROY:KillTimer(hwnd_,1);PostQuitMessage(0);return 0;
        }return DefWindowProcW(hwnd_,msg,wp,lp);
    }
    void createControls(){
        openButton_=CreateWindowW(L"BUTTON",L"Открыть ресурс…",WS_CHILD|WS_VISIBLE|BS_PUSHBUTTON,0,0,0,0,hwnd_,reinterpret_cast<HMENU>(100),instance_,nullptr);
        playButton_=CreateWindowW(L"BUTTON",L"▶ Анимация",WS_CHILD|WS_VISIBLE|BS_AUTOCHECKBOX,0,0,0,0,hwnd_,reinterpret_cast<HMENU>(101),instance_,nullptr);
        CreateWindowW(L"BUTTON",L"Каркас",WS_CHILD|WS_VISIBLE|BS_AUTOCHECKBOX,0,0,0,0,hwnd_,reinterpret_cast<HMENU>(102),instance_,nullptr);
        CreateWindowW(L"BUTTON",L"Скелет",WS_CHILD|WS_VISIBLE|BS_AUTOCHECKBOX,0,0,0,0,hwnd_,reinterpret_cast<HMENU>(103),instance_,nullptr);
        tree_=CreateWindowExW(WS_EX_CLIENTEDGE,WC_TREEVIEWW,L"",WS_CHILD|WS_VISIBLE|TVS_HASBUTTONS|TVS_HASLINES|TVS_LINESATROOT,0,0,0,0,hwnd_,reinterpret_cast<HMENU>(200),instance_,nullptr);
        renderHwnd_=CreateWindowW(L"STATIC",L"",WS_CHILD|WS_VISIBLE|SS_BLACKRECT,0,0,0,0,hwnd_,nullptr,instance_,nullptr);
        info_=CreateWindowExW(WS_EX_CLIENTEDGE,L"EDIT",L"Откройте WAD, PCW или SEG. ЛКМ — вращение, колесо — масштаб.",WS_CHILD|WS_VISIBLE|ES_MULTILINE|ES_READONLY|WS_VSCROLL,0,0,0,0,hwnd_,nullptr,instance_,nullptr);
        rendererReady_=renderer_.init(renderHwnd_);if(!rendererReady_)MessageBoxW(hwnd_,L"Не удалось создать OpenGL-контекст",L"Ошибка",MB_ICONERROR);
    }
    void layout(){RECT rc;GetClientRect(hwnd_,&rc);int w=rc.right,h=rc.bottom,left=310,top=42,bottom=150;
        MoveWindow(openButton_,8,7,145,27,true);MoveWindow(playButton_,162,7,110,27,true);
        HWND wire=GetDlgItem(hwnd_,102),skel=GetDlgItem(hwnd_,103);MoveWindow(wire,282,7,80,27,true);MoveWindow(skel,370,7,80,27,true);
        MoveWindow(tree_,0,top,left,h-top,true);MoveWindow(renderHwnd_,left,top,w-left,h-top-bottom,true);MoveWindow(info_,left,h-bottom,w-left,bottom,true);renderer_.resize();if(currentModel_)renderer_.setModel(currentModel_);
    }
    void openDialog(){wchar_t path[MAX_PATH]{};OPENFILENAMEW ofn{};ofn.lStructSize=sizeof(ofn);ofn.hwndOwner=hwnd_;ofn.lpstrFilter=L"Ресурсы Eragon\0*.wad;*.pcw;*.seg;*.bnk;*.ply;*.brx;*.bsx;*.bsh\0Все файлы\0*.*\0";ofn.lpstrFile=path;ofn.nMaxFile=MAX_PATH;ofn.Flags=OFN_FILEMUSTEXIST;
        if(GetOpenFileNameW(&ofn))open(path);
    }
    void open(const std::wstring&path){try{Bytes data=readFile(path);resources_.clear();std::wstring ext=extension(path);
            if(ext==L".wad")resources_=parseWad(data);else if(ext==L".pcw")resources_=parsePcwResources(data);else{auto r=std::make_unique<Resource>();r->name=baseName(path);r->kind=ext==L".seg"?L"audio":L"binary";r->data=std::move(data);resources_.push_back(std::move(r));}
            TreeView_DeleteAllItems(tree_);itemModels_.clear();for(auto&r:resources_)addResource(r.get(),TVI_ROOT,nullptr);
            SetWindowTextW(hwnd_,(L"Eragon Resource Viewer — "+baseName(path)).c_str());SetWindowTextW(info_,(path+L"\r\nРесурсов: "+std::to_wstring(resources_.size())).c_str());
            if(!resources_.empty()){HTREEITEM first=TreeView_GetRoot(tree_);for(auto&r:resources_)if(r->model){first=TreeView_GetRoot(tree_);while(first){TVITEMW tv{};tv.mask=TVIF_PARAM;tv.hItem=first;TreeView_GetItem(tree_,&tv);if(reinterpret_cast<Resource*>(tv.lParam)==r.get())break;first=TreeView_GetNextItem(tree_,first,TVGN_NEXT);}break;}TreeView_SelectItem(tree_,first);}
        }catch(const std::exception&e){MessageBoxW(hwnd_,widen(e.what()).c_str(),L"Не удалось открыть ресурс",MB_ICONERROR);}}
    void addResource(Resource*r,HTREEITEM parent,std::shared_ptr<Model>owner){if(r->model)owner=r->model;TVINSERTSTRUCTW ins{};ins.hParent=parent;ins.hInsertAfter=TVI_LAST;ins.item.mask=TVIF_TEXT|TVIF_PARAM;ins.item.pszText=const_cast<wchar_t*>(r->name.c_str());ins.item.lParam=reinterpret_cast<LPARAM>(r);HTREEITEM item=TreeView_InsertItem(tree_,&ins);itemModels_[item]=owner;
        for(auto&child:r->children)addResource(child.get(),item,owner);
    }
    void selectItem(HTREEITEM item){TVITEMW tv{};tv.mask=TVIF_PARAM;tv.hItem=item;if(!TreeView_GetItem(tree_,&tv))return;Resource*r=reinterpret_cast<Resource*>(tv.lParam);playing_=false;CheckDlgButton(hwnd_,101,BST_UNCHECKED);currentModel_=itemModels_[item];frame_=0;
        if(currentModel_){renderer_.setModel(currentModel_);EnableWindow(playButton_,currentModel_->animationFrames>0);
            std::wstring text=r->name+L"\r\nЧастей: "+std::to_wstring(currentModel_->meshes.size())+L"\r\nМатериалов назначено: "+std::to_wstring(std::count_if(currentModel_->meshes.begin(),currentModel_->meshes.end(),[](const Mesh&m){return m.levelTexture>=0;}))+L"\r\nКостей: "+std::to_wstring(currentModel_->bones.size())+L"\r\nКадров NM40: "+std::to_wstring(currentModel_->animationFrames)+L"\r\n\r\nЛКМ — вращение, колесо — масштаб.";SetWindowTextW(info_,text.c_str());
        }else{EnableWindow(playButton_,false);if(r->kind==L"texture")renderer_.showTexture(r->data,r->ddsOffset);std::wstring text=r->name+L"\r\nТип: "+r->kind+L"\r\nРазмер: "+std::to_wstring(r->data.size())+L" байт";if(r->kind==L"animation")text+=L"\r\nДлительность: "+std::to_wstring(r->duration)+L" с\r\nТреков: "+std::to_wstring(r->tracks);if(r->kind==L"sct")text+=L"\r\n\r\n"+disassembleScript(r->data);else if(r->kind!=L"texture")text+=L"\r\n\r\n"+hexPreview(r->data);SetWindowTextW(info_,text.c_str());}
    }
    HINSTANCE instance_=nullptr;HWND hwnd_=nullptr,tree_=nullptr,renderHwnd_=nullptr,info_=nullptr,openButton_=nullptr,playButton_=nullptr;Renderer renderer_;bool rendererReady_=false,playing_=false,drag_=false,smoke_=false;int lastX_=0,lastY_=0,frame_=0;ULONGLONG lastFrameTick_=0;
    std::vector<std::unique_ptr<Resource>>resources_;std::unordered_map<HTREEITEM,std::shared_ptr<Model>>itemModels_;std::shared_ptr<Model>currentModel_;
};

int WINAPI wWinMain(HINSTANCE instance,HINSTANCE,LPWSTR cmd,int show){std::wstring path=cmd?cmd:L"";bool smoke=path.rfind(L"--smoke ",0)==0;if(smoke)path=path.substr(8);if(path.rfind(L"--parse-only ",0)==0){path=path.substr(13);if(path.size()>1&&path.front()==L'"'&&path.back()==L'"')path=path.substr(1,path.size()-2);try{auto b=readFile(path);auto r=extension(path)==L".wad"?parseWad(b):parsePcwResources(b);size_t models=0;for(auto&x:r)if(x->model)models++;return models?0:2;}catch(...){return 3;}}if(path.size()>1&&path.front()==L'"'&&path.back()==L'"')path=path.substr(1,path.size()-2);App app;if(!app.init(instance,show,path))return 1;if(smoke)app.enableSmoke();return app.run();}
