#define _POSIX_C_SOURCE 200809L
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <wayland-client.h>
#include <wayland-egl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "xdg-shell-client-protocol.h"
#include "presentation-time-client-protocol.h"

static struct wl_display *display;
static struct wl_compositor *compositor;
static struct xdg_wm_base *wm;
static struct wp_presentation *presentation;
static struct wl_surface *surface;
static struct wl_egl_window *window;
static EGLDisplay ed;
static EGLSurface es;
static EGLContext ec;
static int configured, running=1, failed, width=720, height=450;
static unsigned frame;
static uint64_t start_ns, duration_ns;
struct sample { uint64_t submitted; unsigned frame; };
static uint64_t now_ns(void) {
    struct timespec t; clock_gettime(CLOCK_MONOTONIC,&t);
    return (uint64_t)t.tv_sec*1000000000ull+t.tv_nsec;
}
static void sync_output(void *data,struct wp_presentation_feedback *feedback,struct wl_output *output) {
    (void)data;(void)feedback;(void)output;
}
static void presented(void *data,struct wp_presentation_feedback *feedback,uint32_t hi,uint32_t lo,uint32_t ns,uint32_t refresh,uint32_t seq_hi,uint32_t seq_lo,uint32_t flags) {
    struct sample *s=data;
    uint64_t stamp=(((uint64_t)hi<<32)|lo)*1000000000ull+ns;
    printf("{\"event\":\"presented\",\"frame\":%u,\"submitted_ns\":%llu,\"presented_ns\":%llu,\"refresh_ns\":%u,\"sequence\":%llu,\"flags\":%u}\n",s->frame,(unsigned long long)s->submitted,(unsigned long long)stamp,refresh,(unsigned long long)(((uint64_t)seq_hi<<32)|seq_lo),flags);
    wp_presentation_feedback_destroy(feedback);free(s);
}
static void discarded(void *data,struct wp_presentation_feedback *feedback) {
    struct sample *s=data;
    printf("{\"event\":\"discarded\",\"frame\":%u}\n",s->frame);
    wp_presentation_feedback_destroy(feedback);free(s);
}
static const struct wp_presentation_feedback_listener feedback_listener={.sync_output=sync_output,.presented=presented,.discarded=discarded};
static void clock_id(void *data,struct wp_presentation *p,uint32_t id) {
    (void)data;(void)p;printf("{\"event\":\"clock\",\"clock_id\":%u}\n",id);
}
static const struct wp_presentation_listener presentation_listener={.clock_id=clock_id};
static void draw(void);
static void frame_done(void *data,struct wl_callback *callback,uint32_t stamp) {
    (void)data;(void)stamp;wl_callback_destroy(callback);
    if (now_ns()-start_ns>=duration_ns) {running=0;return;}
    draw();
}
static const struct wl_callback_listener frame_listener={.done=frame_done};
static void draw(void) {
    glViewport(0,0,width,height);
    glClearColor(.04f,.08f,.13f,1);glClear(GL_COLOR_BUFFER_BIT);
    int x=(int)(frame*7u%(unsigned)(width-120));
    glEnable(GL_SCISSOR_TEST);glScissor(x,height/3,120,height/3);
    glClearColor(.45f,.8f,.15f,1);glClear(GL_COLOR_BUFFER_BIT);glDisable(GL_SCISSOR_TEST);
    struct wl_callback *callback=wl_surface_frame(surface);
    wl_callback_add_listener(callback,&frame_listener,NULL);
    struct sample *s=calloc(1,sizeof(*s));if(!s)exit(2);
    s->frame=frame++;s->submitted=now_ns();
    struct wp_presentation_feedback *feedback=wp_presentation_feedback(presentation,surface);
    wp_presentation_feedback_add_listener(feedback,&feedback_listener,s);
    if(!eglSwapBuffers(ed,es)) {fprintf(stderr,"eglSwapBuffers failed: %#x\n",eglGetError());failed=1;running=0;}
}
static void ping(void *data,struct xdg_wm_base *base,uint32_t serial) {(void)data;xdg_wm_base_pong(base,serial);}
static const struct xdg_wm_base_listener wm_listener={.ping=ping};
static void configure_surface(void *data,struct xdg_surface *s,uint32_t serial) {(void)data;xdg_surface_ack_configure(s,serial);configured=1;}
static const struct xdg_surface_listener surface_listener={.configure=configure_surface};
static void configure_top(void *data,struct xdg_toplevel *t,int32_t w,int32_t h,struct wl_array *states) {
    (void)data;(void)t;(void)states;
    if(w>0&&h>0) {width=w;height=h;if(window)wl_egl_window_resize(window,width,height,0,0);}
}
static void close_top(void *data,struct xdg_toplevel *t) {(void)data;(void)t;running=0;}
static const struct xdg_toplevel_listener top_listener={.configure=configure_top,.close=close_top};
static void global(void *data,struct wl_registry *registry,uint32_t name,const char *interface,uint32_t version) {
    (void)data;
    if(!strcmp(interface,"wl_compositor"))compositor=wl_registry_bind(registry,name,&wl_compositor_interface,version<4?version:4);
    else if(!strcmp(interface,"xdg_wm_base")) {wm=wl_registry_bind(registry,name,&xdg_wm_base_interface,1);xdg_wm_base_add_listener(wm,&wm_listener,NULL);}
    else if(!strcmp(interface,"wp_presentation")) {presentation=wl_registry_bind(registry,name,&wp_presentation_interface,1);wp_presentation_add_listener(presentation,&presentation_listener,NULL);}
}
static void removed(void *data,struct wl_registry *r,uint32_t name) {(void)data;(void)r;(void)name;}
static const struct wl_registry_listener registry_listener={.global=global,.global_remove=removed};
int main(int argc,char **argv) {
    setbuf(stdout,NULL);duration_ns=(uint64_t)((argc>1?strtod(argv[1],NULL):12)*1e9);
    if(duration_ns<1000000000ull||duration_ns>60000000000ull)return 2;
    display=wl_display_connect(NULL);if(!display)return 2;
    struct wl_registry *registry=wl_display_get_registry(display);wl_registry_add_listener(registry,&registry_listener,NULL);
    wl_display_roundtrip(display);wl_display_roundtrip(display);
    if(!compositor||!wm||!presentation){fputs("Missing Wayland protocol\n",stderr);return 2;}
    surface=wl_compositor_create_surface(compositor);
    struct xdg_surface *xs=xdg_wm_base_get_xdg_surface(wm,surface);xdg_surface_add_listener(xs,&surface_listener,NULL);
    struct xdg_toplevel *top=xdg_surface_get_toplevel(xs);xdg_toplevel_add_listener(top,&top_listener,NULL);
    xdg_toplevel_set_title(top,"Optimux frame pacing check");xdg_toplevel_set_app_id(top,"org.optimux.PacingProbe");
    wl_surface_commit(surface);while(!configured&&running&&wl_display_dispatch(display)>=0){}
    PFNEGLGETPLATFORMDISPLAYEXTPROC platform=(void*)eglGetProcAddress("eglGetPlatformDisplayEXT");
    if(!platform)return 2;
    ed=platform(EGL_PLATFORM_WAYLAND_EXT,display,NULL);EGLint major,minor,count;EGLConfig config;
    if(!eglInitialize(ed,&major,&minor)||!eglBindAPI(EGL_OPENGL_ES_API))return 2;
    EGLint attrs[]={EGL_SURFACE_TYPE,EGL_WINDOW_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_ES2_BIT,EGL_RED_SIZE,8,EGL_GREEN_SIZE,8,EGL_BLUE_SIZE,8,EGL_NONE};
    if(!eglChooseConfig(ed,attrs,&config,1,&count)||!count)return 2;
    EGLint ca[]={EGL_CONTEXT_CLIENT_VERSION,2,EGL_NONE};ec=eglCreateContext(ed,config,EGL_NO_CONTEXT,ca);
    window=wl_egl_window_create(surface,width,height);es=eglCreateWindowSurface(ed,config,(EGLNativeWindowType)window,NULL);
    if(ec==EGL_NO_CONTEXT||es==EGL_NO_SURFACE||!eglMakeCurrent(ed,es,es,ec))return 2;
    eglSwapInterval(ed,0);
    printf("{\"event\":\"renderer\",\"renderer\":\"%s\",\"vendor\":\"%s\"}\n",glGetString(GL_RENDERER),glGetString(GL_VENDOR));
    start_ns=now_ns();draw();while(running&&wl_display_dispatch(display)>=0){}
    wl_display_roundtrip(display);wl_display_roundtrip(display);
    eglMakeCurrent(ed,EGL_NO_SURFACE,EGL_NO_SURFACE,EGL_NO_CONTEXT);eglDestroySurface(ed,es);eglDestroyContext(ed,ec);eglTerminate(ed);
    wl_egl_window_destroy(window);xdg_toplevel_destroy(top);xdg_surface_destroy(xs);wl_surface_destroy(surface);wl_display_disconnect(display);
    return failed ? 2 : 0;
}
