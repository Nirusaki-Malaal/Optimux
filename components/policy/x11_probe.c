/* Read-only XRes client provenance. Never changes a window or display route. */
#define _POSIX_C_SOURCE 200809L
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/extensions/XRes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int ignore_error(Display *d, XErrorEvent *e) { (void)d; (void)e; return 0; }
static void quoted(const char *s) {
    putchar('"');
    for (const unsigned char *p=(const unsigned char *)(s?s:""); *p; p++) {
        if (*p=='"' || *p=='\\') { putchar('\\'); putchar(*p); }
        else if (*p<32) printf("\\u%04x",*p);
        else putchar(*p);
    }
    putchar('"');
}
static int start_time(pid_t pid,char *out,size_t size) {
    char path[80],line[8192],*save,*s;
    struct stat st;
    snprintf(path,sizeof(path),"/proc/%d",pid);
    if (stat(path,&st) || st.st_uid!=getuid()) return 0;
    snprintf(path,sizeof(path),"/proc/%d/stat",pid);
    FILE *f=fopen(path,"r");
    if (!f) return 0;
    s=fgets(line,sizeof(line),f); fclose(f);
    if (!s || !(s=strrchr(line,')'))) return 0;
    s=strtok_r(s+1," ",&save);
    for (int i=0;i<19 && s;i++) s=strtok_r(NULL," ",&save);
    if (!s || strlen(s)>=size) return 0;
    snprintf(out,size,"%s",s);return 1;
}
int main(int argc,char **argv) {
    if (argc!=2) return 2;
    Display *d=XOpenDisplay(argv[1]);
    if (!d) return 3;
    XSetErrorHandler(ignore_error);
    int major=0,minor=0;
    if (!XResQueryVersion(d,&major,&minor) || major<1 || (major==1 && minor<2)) { XCloseDisplay(d);return 4; }
    Window root=DefaultRootWindow(d),parent,*children=NULL;
    unsigned int count=0;int comma=0;
    if (!XQueryTree(d,root,&root,&parent,&children,&count) || count>4096) { XCloseDisplay(d);return 5; }
    printf("{\"windows\":[");
    for (unsigned int i=0;i<count;i++) {
        XClassHint hint={0};
        if (!XGetClassHint(d,children[i],&hint)) continue;
        XResClientIdSpec spec={.client=children[i],.mask=XRES_CLIENT_ID_PID_MASK};
        XResClientIdValue *ids=NULL;long n=0;pid_t pid=-1;
        if (XResQueryClientIds(d,1,&spec,&n,&ids)==Success) {
            for (long k=0;k<n;k++) { pid=XResGetClientPid(&ids[k]);if (pid>0) break; }
            XResClientIdsDestroy(n,ids);
        }
        char start[64];
        if (pid>0 && start_time(pid,start,sizeof(start))) {
            char *name=NULL;unsigned char *utf8=NULL;unsigned long length=0,after=0;int format=0;Atom actual;
            Atom prop=XInternAtom(d,"_NET_WM_NAME",True),type=XInternAtom(d,"UTF8_STRING",True);
            if (prop!=None && type!=None && XGetWindowProperty(d,children[i],prop,0,4096,False,type,&actual,&format,&length,&after,&utf8)==Success && actual==type && format==8 && !after && utf8) name=(char *)utf8;
            char *legacy=NULL;
            if (!name) { XFetchName(d,children[i],&legacy);name=legacy; }
            if (comma++) putchar(',');
            printf("{\"xid\":%lu,\"pid\":%d,\"start\":",children[i],pid);quoted(start);
            printf(",\"classes\":[");quoted(hint.res_name);putchar(',');quoted(hint.res_class);
            printf("],\"title\":");quoted(name);printf("}");
            if (utf8) XFree(utf8);
            if (legacy) XFree(legacy);
        }
        if (hint.res_name) XFree(hint.res_name);
        if (hint.res_class) XFree(hint.res_class);
    }
    printf("]}\n");
    if (children) XFree(children);
    XCloseDisplay(d);return 0;
}
