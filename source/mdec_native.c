/* PSX STR MDEC bitstream decoder. Uses the standard MPEG-1 run/level codes. */
#include <stdint.h>
#include <stddef.h>
#include <math.h>
#include <string.h>

#define API __declspec(dllexport)
typedef struct { uint16_t code; uint8_t bits,run,level; } VLC;
static const VLC ac[] = {
#include "mdec_vlc.inc"
};
static const VLC lain_ac[] = {
#include "mdec_lain_vlc.inc"
};
static const uint8_t zigzag[64]={
 0,1,8,16,9,2,3,10,17,24,32,25,18,11,4,5,12,19,26,33,40,48,41,34,27,20,13,6,7,14,21,28,
 35,42,49,56,57,50,43,36,29,22,15,23,30,37,44,51,58,59,52,45,38,31,39,46,53,60,61,54,47,55,62,63
};
static const uint8_t quant[64]={
 2,16,19,22,26,27,29,34,16,16,22,24,27,29,34,37,19,22,26,27,29,34,34,38,22,22,26,27,29,34,37,40,
 22,26,27,29,32,35,40,48,26,27,29,32,35,40,48,58,26,27,29,34,38,46,56,69,27,29,35,38,46,56,69,83
};
static uint8_t ac_lookup[65536];
static uint8_t lain_lookup[65536];
static float basis[8][8];

API void mdec_init(void) {
    for (unsigned i=0;i<sizeof(ac)/sizeof(ac[0]);i++) {
        unsigned fill=1u<<(16-ac[i].bits), first=ac[i].code*fill;
        for (unsigned j=0;j<fill;j++) ac_lookup[first+j]=(uint8_t)(i+1);
    }
    for (unsigned i=0;i<sizeof(lain_ac)/sizeof(lain_ac[0]);i++) {
        unsigned fill=1u<<(16-lain_ac[i].bits), first=lain_ac[i].code*fill;
        for (unsigned j=0;j<fill;j++) lain_lookup[first+j]=(uint8_t)(i+1);
    }
    for (int x=0;x<8;x++)
        for (int u=0;u<8;u++)
            basis[x][u]=(float)(cos((2*x+1)*u*3.14159265358979323846/16.0)*(u ? .5 : .3535533905932738));
}

typedef struct { const uint8_t *p; size_t byte,end; uint64_t buffer; unsigned bits; int bad,lain; } Reader;
static unsigned peek(Reader *r,unsigned n) {
    if (r->lain) {
        while (r->bits<n && r->byte<r->end) {
            r->buffer=(r->buffer<<8)|r->p[r->byte++];
            r->bits+=8;
        }
    } else
    while (r->bits<n && r->byte+1<r->end) {
        r->buffer=(r->buffer<<16)|r->p[r->byte]|((uint64_t)r->p[r->byte+1]<<8);
        r->byte+=2; r->bits+=16;
    }
    if (r->bits<n) return (unsigned)(r->buffer<<(n-r->bits))&((1u<<n)-1u);
    return (unsigned)(r->buffer>>(r->bits-n))&((1u<<n)-1u);
}
static unsigned take(Reader *r,unsigned n) {
    unsigned value=peek(r,n);
    if (r->bits<n) {r->bad=1;return 0;}
    r->bits-=n;
    return value;
}
static int signed_code(unsigned value,unsigned n) {
    return (int)value-((value&(1u<<(n-1))) ? (int)(1u<<n) : 0);
}
static const char *const chroma_dc[]={"00","01","10","110","1110","11110","111110","1111110","11111110"};
static const char *const luma_dc[]={"100","00","01","101","110","1110","11110","111110","1111110"};
static int read_delta(Reader *r,int chroma) {
    const char *const *codes=chroma ? chroma_dc : luma_dc;
    unsigned p=peek(r,8);
    for (unsigned n=0;n<9;n++) {
        const char *s=codes[n];
        unsigned length=0, code=0;
        for (;*s;s++,length++) code=code*2+(unsigned)(*s-'0');
        if ((p>>(8-length))!=code) continue;
        take(r,length);
        if (!n) return 0;
        unsigned bits=take(r,n);
        return 4*((int)bits-((bits&(1u<<(n-1))) ? 0 : (int)((1u<<n)-1)));
    }
    r->bad=1; return 0;
}
static void inverse(const float *coeff,float *pixels) {
    float tmp[64];
    for (int v=0;v<8;v++)
        for (int x=0;x<8;x++) {
            float sum=0;
            for (int u=0;u<8;u++) sum+=basis[x][u]*coeff[v*8+u];
            tmp[v*8+x]=sum;
        }
    for (int y=0;y<8;y++)
        for (int x=0;x<8;x++) {
            float sum=0;
            for (int v=0;v<8;v++) sum+=basis[y][v]*tmp[v*8+x];
            pixels[y*8+x]=sum;
        }
}
static int block(Reader *r,int scale,int dc,float *pixels) {
    float coeff[64]={0};
    int scan=0;
    coeff[0]=(float)(dc*2);
    while (!r->bad) {
        if (peek(r,2)==2) {
            take(r,2);
            if (!scan) for (int i=0;i<64;i++) pixels[i]=coeff[0]*.125f;
            else inverse(coeff,pixels);
            return !r->bad;
        }
        int run,level;
        if (peek(r,6)==1) {
            take(r,6);run=(int)take(r,6);
            if (r->lain) {
                unsigned value=take(r,8);
                if (!value) level=(int)take(r,8);
                else if (value==128) level=(int)take(r,8)-256;
                else level=signed_code(value,8);
            } else level=signed_code(take(r,10),10);
        } else {
            unsigned id=(r->lain ? lain_lookup : ac_lookup)[peek(r,16)];
            if (!id) return 0;
            VLC code=(r->lain ? lain_ac : ac)[id-1];
            take(r,code.bits);run=code.run;level=take(r,1) ? -code.level : code.level;
        }
        scan+=run+1;
        if (scan>=64) return 0;
        int j=zigzag[scan];
        coeff[j]=(float)((level*quant[j]*scale+4)>>3);
    }
    return 0;
}
static uint8_t byte_color(float value) {
    return (uint8_t)(value<0 ? 0 : value>255 ? 255 : (int)(value+.5f));
}
static int decode_picture(Reader reader,unsigned width,unsigned height,uint8_t *rgb,
                          int version,int scale,const uint16_t *table) {
    int dc[3]={0,0,0};
    size_t block_index=0;
    for (unsigned x=0;x<width;x+=16) {
        for (unsigned y=0;y<height;y+=16) {
            float pixels[6][64];
            for (int component=0;component<6;component++) {
                int channel=component<2 ? component : 2;
                int value;
                int block_scale=scale;
                if (reader.lain && component<2) block_scale=reader.p[1];
                if (table) {
                    unsigned code=table[block_index++];
                    value=signed_code(code&1023,10);
                    block_scale=(int)(code>>10);
                } else if (version==3) {
                    dc[channel]+=read_delta(&reader,component<2);
                    value=dc[channel];
                } else value=signed_code(take(&reader,10),10);
                if (value < -512 || value > 511 || !block(&reader,block_scale,value,pixels[component])) return -3;
            }
            for (unsigned row=0;row<16 && y+row<height;row++) {
                for (unsigned col=0;col<16 && x+col<width;col++) {
                    unsigned c=(row/2)*8+col/2, l=(row%8)*8+col%8, b=2+(row/8)*2+col/8;
                    float Y=pixels[b][l]+128.f, Cr=pixels[0][c], Cb=pixels[1][c];
                    size_t p=((size_t)(y+row)*width+x+col)*3;
                    rgb[p]=byte_color(Y+1.402f*Cr);
                    rgb[p+1]=byte_color(Y-.344136f*Cb-.714136f*Cr);
                    rgb[p+2]=byte_color(Y+1.772f*Cb);
                }
            }
        }
    }
    return 0;
}
API int mdec_decode(const uint8_t *data,size_t length,unsigned width,unsigned height,uint8_t *rgb) {
    if (length<8 || data[2]!=0 || data[3]!=0x38 || !width || !height || width>4096 || height>4096) return -1;
    int scale=data[4]+256*data[5], version=data[6]+256*data[7];
    if (version<1 || version>3 || scale<1 || scale>63) return -2;
    Reader reader={data,8,length,0,0,0,0};
    return decode_picture(reader,width,height,rgb,version,scale,NULL);
}
API int mdec_decode_iki(const uint8_t *data,size_t length,size_t offset,unsigned width,
                        unsigned height,const uint16_t *table,uint8_t *rgb) {
    if (offset>=length || !width || !height || width>4096 || height>4096 || !table) return -1;
    Reader reader={data,offset,length,0,0,0,0};
    return decode_picture(reader,width,height,rgb,0,0,table);
}
API int mdec_decode_lain(const uint8_t *data,size_t length,unsigned width,unsigned height,uint8_t *rgb) {
    if (length<8 || !width || !height || width>4096 || height>4096 ||
        data[0]<1 || data[0]>63 || data[1]<1 || data[1]>63 || data[6] || data[7]) return -1;
    Reader reader={data,8,length,0,0,0,1};
    return decode_picture(reader,width,height,rgb,2,data[0],NULL);
}

typedef struct {uint8_t *p; size_t at,capacity; unsigned word,bits; int bad;} Writer;
static void put(Writer *w,unsigned value,unsigned n) {
    for (unsigned bit=n;bit>0;bit--) {
        w->word=(w->word<<1)|((value>>(bit-1))&1);
        if (++w->bits==16) {
            if (w->at+2>w->capacity) {w->bad=1; return;}
            w->p[w->at++]=(uint8_t)w->word;
            w->p[w->at++]=(uint8_t)(w->word>>8);
            w->word=0;w->bits=0;
        }
    }
}
static void forward(const float *pixels,float *coeff) {
    float tmp[64];
    for (int y=0;y<8;y++)
        for (int u=0;u<8;u++) {
            float sum=0;
            for (int x=0;x<8;x++) sum+=basis[x][u]*pixels[y*8+x];
            tmp[y*8+u]=sum;
        }
    for (int v=0;v<8;v++)
        for (int u=0;u<8;u++) {
            float sum=0;
            for (int y=0;y<8;y++) sum+=basis[y][v]*tmp[y*8+u];
            coeff[v*8+u]=sum;
        }
}
static void write_delta(Writer *w,int delta,int chroma) {
    unsigned magnitude=(unsigned)(delta<0 ? -delta : delta), n=0;
    for (;magnitude;magnitude>>=1) n++;
    if (n>8) {w->bad=1;return;}
    const char *code=(chroma ? chroma_dc : luma_dc)[n];
    for (;*code;code++) put(w,(unsigned)(*code-'0'),1);
    if (n) put(w,(unsigned)(delta<0 ? delta+(1<<n)-1 : delta),n);
}
static void emit_ac(Writer *w,int run,int level) {
    int magnitude=level<0 ? -level : level;
    for (unsigned i=0;i<sizeof(ac)/sizeof(ac[0]);i++)
        if (ac[i].run==run && ac[i].level==magnitude) {
            put(w,ac[i].code,ac[i].bits);put(w,level<0,1);return;
        }
    put(w,1,6);put(w,(unsigned)run,6);put(w,(unsigned)level&1023,10);
}
static void emit_block(Writer *w,const float *pixels,int scale,int version,
                       int *previous,int chroma,unsigned *words) {
    float coeff[64];
    forward(pixels,coeff);
    int dc=(int)lroundf(coeff[0]/(version==3 ? 8.f : 2.f));
    int max=version==3 ? 127 : 511;
    if (dc>max) dc=max;
    if (dc< -max-1) dc= -max-1;
    if (version==3) {write_delta(w,dc-*previous,chroma);*previous=dc;}
    else put(w,(unsigned)dc&1023,10);
    (*words)++;
    int run=0;
    for (int i=1;i<64 && !w->bad;i++) {
        unsigned k=zigzag[i];
        int level=(int)lroundf(coeff[k]*8.f/(quant[k]*scale));
        if (!level) {run++;continue;}
        if (level>511) level=511;
        if (level< -512) level= -512;
        emit_ac(w,run,level);
        (*words)++;
        run=0;
    }
    put(w,2,2);
    (*words)++;
}
API int mdec_encode(const uint8_t *rgb,unsigned width,unsigned height,int version,int scale,
                    uint8_t *data,size_t capacity) {
    if (!width || !height || width>4096 || height>4096 || capacity<8 ||
        scale<1 || scale>63 || version<2 || version>3) return -1;
    Writer w={data,8,capacity,0,0,0};
    int previous[3]={0,0,0};
    unsigned words=0;
    for (unsigned x=0;x<width && !w.bad;x+=16) {
        for (unsigned y=0;y<height && !w.bad;y+=16) {
            float blocks[6][64]={{0}};
            for (unsigned row=0;row<16;row++) {
                for (unsigned col=0;col<16;col++) {
                    unsigned py=y+row<height ? y+row : height-1;
                    unsigned px=x+col<width ? x+col : width-1;
                    const uint8_t *p=rgb+((size_t)py*width+px)*3;
                    unsigned c=(row/2)*8+col/2, l=(row%8)*8+col%8, b=2+(row/8)*2+col/8;
                    blocks[0][c]+=(.5f*p[0]-.418688f*p[1]-.081312f*p[2])*.25f;
                    blocks[1][c]+=(-.168736f*p[0]-.331264f*p[1]+.5f*p[2])*.25f;
                    blocks[b][l]=.299f*p[0]+.587f*p[1]+.114f*p[2]-128.f;
                }
            }
            for (int b=0;b<6 && !w.bad;b++)
                emit_block(&w,blocks[b],scale,version,&previous[b<2 ? b : 2],b<2,&words);
        }
    }
    if (w.bad) return -2;
    put(&w,version==2 ? 0x1ffu : 0x3ffu,10);
    if (w.bits) put(&w,0,16-w.bits);
    if (w.at&3) put(&w,0,16);
    if (w.bad) return -2;
    unsigned count=((words+63)/64)*32;
    if (count>65535) return -1;
    data[0]=(uint8_t)count;data[1]=(uint8_t)(count>>8);
    data[2]=0;data[3]=0x38;data[4]=(uint8_t)scale;data[5]=0;data[6]=(uint8_t)version;data[7]=0;
    return (int)w.at;
}
