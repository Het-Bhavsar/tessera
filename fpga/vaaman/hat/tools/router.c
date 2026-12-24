// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
// Two-layer negotiated-congestion router on a 5 mil grid. Layer 0 = top (signals), 1 = bottom (kept as ground plane).
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#define G 5.0
#define MAXN 400
static int N; static float CLR=7.4, VR=13.8;
typedef unsigned short u16;
// classes of the thing being placed: 0 = 10 mil track, 1 = 20 mil track, 2 = via
static float HW[3]={5,10,13.8};
static short *fix[3][2]; static u16 *occ[3][2]; static u16 *halo[2],*slot[2]; static float *hist[2]; static unsigned char *novia;
#define ID(x,y) ((y)*N+(x))
typedef struct {int x,y,lay;float px,py;} Term;      // lay 0 = top only, 2 = both
typedef struct {char name[40];int net,cls,nt,gnd,prio;float sens;Term t[128];int nseg,cap;int (*seg)[5];int nv,(*via)[2];int bad;float len;} Net; // seg: x1 y1 x2 y2 layer
static Net nets[MAXN];static int nn;
static void stamp_fix(int c,int l,float x1,float y1,float x2,float y2,float r,int net){ // capsule
  float R=r+CLR+HW[c]; int a=floor((fmin(x1,x2)-R)/G),b=ceil((fmax(x1,x2)+R)/G),d=floor((fmin(y1,y2)-R)/G),e=ceil((fmax(y1,y2)+R)/G);
  float dx=x2-x1,dy=y2-y1,L=dx*dx+dy*dy;
  for(int y=d<0?0:d;y<=e&&y<N;y++)for(int x=a<0?0:a;x<=b&&x<N;x++){float t=L>0?((x*G-x1)*dx+(y*G-y1)*dy)/L:0;t=t<0?0:t>1?1:t;float u=x*G-x1-t*dx,v=y*G-y1-t*dy;
    if(u*u+v*v<R*R){short*f=&fix[c][l][ID(x,y)];if(*f==0)*f=net;else if(*f!=net)*f=-1;}}}
static int *mark,mk;
static void disk(u16*m,int cx,int cy,float R,int s){int r=ceil(R/G);for(int j=-r;j<=r;j++)for(int i=-r;i<=r;i++){if((i*i+j*j)*G*G>=R*R)continue;int x=cx+i,y=cy+j;if(x<0||y<0||x>=N||y>=N)continue;int k=ID(x,y);if(mark[k]==mk)continue;mark[k]=mk;m[k]+=s;}}
static void apply(Net*n,int s){
  float h=n->cls?10:5;
  for(int l=0;l<2;l++){ for(int c=0;c<5;c++){ mk++; u16*m=c<3?occ[c][l]:c==3?halo[l]:slot[1-l]; float R=c<3?h+CLR+HW[c]:c==3?h+CLR+5+12:h+9;
      for(int i=0;i<n->nseg;i++){int*q=n->seg[i];if(q[4]!=l)continue;int dx=(q[2]>q[0])-(q[2]<q[0]),dy=(q[3]>q[1])-(q[3]<q[1]),x=q[0],y=q[1];for(;;){disk(m,x,y,R,s);if(x==q[2]&&y==q[3])break;x+=dx;y+=dy;}}
      float Rv=c<3?VR+CLR+HW[c]:c==3?VR+CLR+5+8:0; if(Rv>0)for(int i=0;i<n->nv;i++)disk(m,n->via[i][0],n->via[i][1],Rv,s);}}}
// ground nets may touch each other: lift the other ground nets while one is routed or checked; gv keeps their drills apart
static unsigned char*gv;
static void others(Net*n,int s){if(n->net!=1)return;for(int i=0;i<nn;i++){Net*o=&nets[i];if(o==n||o->net!=1||(!o->nseg&&!o->nv))continue;apply(o,s);
  for(int j=0;j<o->nv;j++){int x=o->via[j][0],y=o->via[j][1];for(int b=-6;b<=6;b++)for(int a=-6;a<=6;a++)if((a||b)&&a*a+b*b<=36){int X=x+a,Y=y+b;if(X>=0&&Y>=0&&X<N&&Y<N)gv[ID(X,Y)]-=s;}}}}
typedef struct{float f;int k;}H;static H*hp;static int hn;
static void push(float f,int k){int i=hn++;while(i&&hp[(i-1)/2].f>f){hp[i]=hp[(i-1)/2];i=(i-1)/2;}hp[i].f=f;hp[i].k=k;}
static int pop(void){int r=hp[0].k;H e=hp[--hn];int i=0;for(;;){int c=2*i+1;if(c>=hn)break;if(c+1<hn&&hp[c+1].f<hp[c].f)c++;if(hp[c].f>=e.f)break;hp[i]=hp[c];i=c;}hp[i]=e;return r;}
static float*gs;static int*par,*seen,sk;static unsigned char*dirv,*closed;
static float FS=4,FB=2,SLOT=0.9,BOT=3.0,VIAC=22,pf=1;                    // costs in grid steps
static inline float cellcost(Net*n,int l,int k){short f=fix[n->cls][l][k];if(f&&f!=n->net)return -1;
  int F=n->sens>=1;float c=1+SLOT*(F?FS:1)*(slot[l][k]>0)+n->sens*(halo[l][k]>0);if(l)c*=BOT*(F?FB:1);return c+pf*occ[n->cls][l][k]*(1+hist[l][k])+hist[l][k]*0.3f;}
static inline float viacost(Net*n,int k){for(int l=0;l<2;l++){short f=fix[2][l][k];if(f&&f!=n->net)return -1;}if(novia[k]||(n->net==1&&gv[k]))return -1;return VIAC+pf*3*(occ[2][0][k]+occ[2][1][k])*(1+hist[0][k]+hist[1][k]);}
static int DX[8]={1,1,0,-1,-1,-1,0,1},DY[8]={0,1,1,1,0,-1,-1,-1};
static int route(Net*n){
  int M=N*N;n->nseg=n->nv=0;n->len=0;char done[128]={0};static int tree[400000];int tn=0;
  tree[tn++]=ID(n->t[0].x,n->t[0].y); if(n->t[0].lay==2)tree[tn++]=ID(n->t[0].x,n->t[0].y)+M; done[0]=1;int left=n->gnd?1:n->nt-1;
  while(left--){
    sk++;hn=0;for(int i=0;i<tn;i++){int k=tree[i];seen[k]=sk;gs[k]=0;par[k]=-1;closed[k]=0;dirv[k]=8;float h=0;if(!n->gnd){h=1e9;int x=k%M%N,y=k%M/N;for(int t=0;t<n->nt;t++)if(!done[t]){float a=abs(x-n->t[t].x),b=abs(y-n->t[t].y);h=fminf(h,fmaxf(a,b)+.414f*fminf(a,b));}}push(h,k);}
    int goal=-1,gt=-1;
    while(hn){int k=pop();if(closed[k]&&seen[k]==sk)continue;closed[k]=1;int l=k/M,b=k%M,x=b%N,y=b/N;
      if(n->gnd){if(l==1){goal=k;break;}}
      else{for(int t=0;t<n->nt;t++)if(!done[t]&&n->t[t].x==x&&n->t[t].y==y&&(l==0||n->t[t].lay==2)){goal=k;gt=t;break;}if(goal>=0)break;}
      for(int d=0;d<9;d++){int q;float c;
        if(d<8){int X=x+DX[d],Y=y+DY[d];if(X<4||Y<4||X>=N-4||Y>=N-4)continue;q=l*M+ID(X,Y);c=cellcost(n,l,ID(X,Y));if(c<0)continue;if(d&1)c*=1.4142f;
          int e=dirv[k];if(e<8){int a=abs(d-e);if(a>4)a=8-a;if(a>=3)continue;c+=a*0.6f;}}
        else{q=(1-l)*M+b;c=viacost(n,b);if(c<0)continue;float z=cellcost(n,1-l,b);if(z<0)continue;c+=z;}
        float g=gs[k]+c;if(seen[q]==sk&&(closed[q]||gs[q]<=g))continue;seen[q]=sk;gs[q]=g;closed[q]=0;par[q]=k;dirv[q]=d;
        float h=0;if(!n->gnd){h=1e9;int X=q%M%N,Y=q%M/N;for(int t=0;t<n->nt;t++)if(!done[t]){float a=abs(X-n->t[t].x),bb=abs(Y-n->t[t].y);h=fminf(h,fmaxf(a,bb)+.414f*fminf(a,bb));}}
        push(g+h,q);}}
    if(goal<0)return 0; if(!n->gnd)done[gt]=1;
    int k=goal;while(par[k]>=0){int p=par[k];int l=k/M,x=k%M%N,y=k%M/N,X=p%M%N,Y=p%M/N;
      if(p/M!=l){n->via=realloc(n->via,sizeof(int[2])*(n->nv+1));n->via[n->nv][0]=x;n->via[n->nv++][1]=y;}
      else{n->len+=hypotf(x-X,y-Y)*G;int*s=n->nseg?n->seg[n->nseg-1]:0;if(s&&s[4]==l&&s[2]==x&&s[3]==y&&((s[2]>s[0])-(s[2]<s[0]))==(X>x)-(X<x)&&((s[3]>s[1])-(s[3]<s[1]))==(Y>y)-(Y<y)){s[2]=X;s[3]=Y;}
        else{if(n->nseg==n->cap){n->cap=n->cap*2+64;n->seg=realloc(n->seg,sizeof(int[5])*n->cap);}int*t=n->seg[n->nseg++];t[0]=x;t[1]=y;t[2]=X;t[3]=Y;t[4]=l;}}
      tree[tn++]=k;k=p;}
    if(gt>=0&&n->t[gt].lay==2){int b=goal%M;tree[tn++]=b;tree[tn++]=b+M;}
  }
  return 1;}
static int conflicts(Net*n,int addh){ // called with n removed from the maps
  int M=0;for(int i=0;i<n->nseg;i++){int*q=n->seg[i];int dx=(q[2]>q[0])-(q[2]<q[0]),dy=(q[3]>q[1])-(q[3]<q[1]),x=q[0],y=q[1];for(;;){int k=ID(x,y);if(occ[n->cls][q[4]][k]){M++;if(addh)hist[q[4]][k]+=.6;}if(x==q[2]&&y==q[3])break;x+=dx;y+=dy;}}
  for(int i=0;i<n->nv;i++){int k=ID(n->via[i][0],n->via[i][1]);for(int l=0;l<2;l++)if(occ[2][l][k]){M++;if(addh)hist[l][k]+=.6;}}return M;}
int main(int c,char**v){
  float W;int iters=60;if(c>2)SLOT=atof(v[2]);if(c>4){FS=atof(v[3]);FB=atof(v[4]);}scanf("%f %f %f %d",&W,&BOT,&VIAC,&iters);int ne;static float ex[64],ey[64];scanf("%d",&ne);for(int i=0;i<ne;i++)scanf("%f %f",&ex[i],&ey[i]);N=(int)(W/G)+1;int M=N*N;
  for(int i=0;i<3;i++)for(int l=0;l<2;l++){fix[i][l]=calloc(M,2);occ[i][l]=calloc(M,2);}for(int l=0;l<2;l++){halo[l]=calloc(M,2);slot[l]=calloc(M,2);hist[l]=calloc(M,4);}
  novia=calloc(M,1);gv=calloc(M,1);mark=calloc(M,4);hp=malloc(sizeof(H)*40000000);gs=malloc(8*M);par=malloc(8*M);seen=calloc(2*M,4);dirv=malloc(2*M);closed=malloc(2*M);
  for(int i=0;i<3;i++)for(int l=0;l<2;l++)for(int y=0;y<N;y++)for(int x=0;x<N;x++){float d=1e9,px=x*G,py=y*G;int in=0;for(int e=0,f=ne-1;e<ne;f=e++){float ax=ex[f],ay=ey[f],bx=ex[e]-ax,by=ey[e]-ay,t=((px-ax)*bx+(py-ay)*by)/(bx*bx+by*by);t=t<0?0:t>1?1:t;d=fminf(d,hypotf(px-ax-t*bx,py-ay-t*by));if((ey[e]>py)!=(ey[f]>py)&&px<(ex[f]-ex[e])*(py-ey[e])/(ey[f]-ey[e])+ex[e])in=!in;}if(!in||d<16+HW[i]){fix[i][l][ID(x,y)]=-1;}}
  int np;scanf("%d",&np);while(np--){float a,b,d,e,r;int l,net,hole;scanf("%f %f %f %f %f %d %d %d",&a,&b,&d,&e,&r,&l,&net,&hole);
    for(int i=0;i<3;i++)for(int L=0;L<2;L++)if(l==2||l==L)stamp_fix(i,L,a,b,d,e,r,net);
    float R=r+VR+5;for(int y=fmax(0,(fmin(b,e)-R)/G);y<=(fmax(b,e)+R)/G&&y<N;y++)for(int x=fmax(0,(fmin(a,d)-R)/G);x<=(fmax(a,d)+R)/G&&x<N;x++){float dx=d-a,dy=e-b,L=dx*dx+dy*dy,t=L>0?((x*G-a)*dx+(y*G-b)*dy)/L:0;t=t<0?0:t>1?1:t;float p=x*G-a-t*dx,q=y*G-b-t*dy;if(p*p+q*q<R*R)novia[ID(x,y)]=1;}}
  scanf("%d",&nn);for(int i=0;i<nn;i++){Net*n=&nets[i];scanf("%39s %d %d %d %d %f %d",n->name,&n->net,&n->cls,&n->gnd,&n->prio,&n->sens,&n->nt);for(int t=0;t<n->nt;t++){Term*q=&n->t[t];scanf("%f %f %d",&q->px,&q->py,&q->lay);q->x=lroundf(q->px/G);q->y=lroundf(q->py/G);}}
  int fail=0;pf=.6;
  for(int it=0;it<iters;it++){int tot=0,re=0;fail=0;
    for(int i=0;i<nn;i++){Net*n=&nets[i];
      others(n,-1);if(it){apply(n,-1);int k=conflicts(n,1);if(!k&&!n->bad&&!(it<4)){apply(n,1);others(n,1);continue;}}
      re++;n->bad=!route(n);if(n->bad){fail++;if(it==iters-1||it==2)fprintf(stderr,"  no path: %s\n",n->name);}
      apply(n,1);others(n,1);}
    for(int i=0;i<nn;i++){others(&nets[i],-1);apply(&nets[i],-1);tot+=conflicts(&nets[i],0);apply(&nets[i],1);others(&nets[i],1);}
    fprintf(stderr,"pass %d: rerouted %d, conflicts %d, failed %d\n",it,re,tot,fail);
    if(!tot&&!fail&&it>=4)break;pf=fminf(pf*1.35f,400);}
  // polish: every net once more with the others fixed, hard rules
  pf=1e5;for(int r=0;r<2;r++)for(int i=0;i<nn;i++){Net*n=&nets[i];others(n,-1);apply(n,-1);if(n->bad){apply(n,1);others(n,1);continue;}Net o=*n;n->seg=0;n->via=0;n->cap=0;if(!route(n)||conflicts(n,0)){free(n->seg);free(n->via);*n=o;}else{free(o.seg);free(o.via);}apply(n,1);others(n,1);}
  for(int i=0;i<nn;i++){Net*n=&nets[i];printf("N %s %d\n",n->name,n->bad);for(int k=0;k<n->nseg;k++)printf("S %g %g %g %g %d\n",n->seg[k][0]*G,n->seg[k][1]*G,n->seg[k][2]*G,n->seg[k][3]*G,n->seg[k][4]);for(int k=0;k<n->nv;k++)printf("V %g %g\n",n->via[k][0]*G,n->via[k][1]*G);}
  // stitching vias for the ground planes
  int st=(int)(atof(c>1?v[1]:"150")/G),ns=0;for(int y=st/2;y<N;y+=st)for(int x=st/2;x<N;x+=st){int best=-1,bd=99;for(int j=-6;j<=6;j++)for(int i=-6;i<=6;i++){int X=x+i,Y=y+j;if(X<0||Y<0||X>=N||Y>=N)continue;int k=ID(X,Y);if(novia[k]||occ[2][0][k]||occ[2][1][k])continue;short a=fix[2][0][k],b=fix[2][1][k];if((a&&a!=1)||(b&&b!=1))continue;if(i*i+j*j<bd){bd=i*i+j*j;best=k;}}
    if(best>=0){printf("V0 %g %g\n",best%N*G,best/N*G);ns++;Net s;memset(&s,0,sizeof s);int w[1][2]={{best%N,best/N}};s.via=w;s.nv=1;apply(&s,1);}}
  fprintf(stderr,"stitching vias %d\n",ns);return fail;}
