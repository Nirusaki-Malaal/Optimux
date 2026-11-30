/* Create a real Wayland EGL context without changing outputs or opening a window. */
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <wayland-client.h>
#include <stdio.h>
#include <stdlib.h>

static void fail(const char *what) {
    fprintf(stderr, "%s failed (EGL 0x%x)\n", what, eglGetError());
    exit(1);
}
int main(void) {
    struct wl_display *wl = wl_display_connect(NULL);
    if (!wl) { fputs("Wayland connection failed\n", stderr); return 1; }
    PFNEGLGETPLATFORMDISPLAYEXTPROC platform = (void *)eglGetProcAddress("eglGetPlatformDisplayEXT");
    if (!platform) fail("platform display extension");
    EGLDisplay d = platform(EGL_PLATFORM_WAYLAND_EXT, wl, NULL);
    EGLint major, minor, count;
    if (d == EGL_NO_DISPLAY || !eglInitialize(d, &major, &minor)) fail("Wayland EGL initialization");
    if (!eglBindAPI(EGL_OPENGL_ES_API)) fail("GLES API binding");
    EGLint attrs[] = { EGL_SURFACE_TYPE, EGL_WINDOW_BIT, EGL_RENDERABLE_TYPE,
        EGL_OPENGL_ES2_BIT, EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_NONE };
    EGLConfig config;
    if (!eglChooseConfig(d, attrs, &config, 1, &count) || count < 1) fail("config selection");
    EGLint context_attrs[] = { EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE };
    EGLContext context = eglCreateContext(d, config, EGL_NO_CONTEXT, context_attrs);
    if (context == EGL_NO_CONTEXT) fail("context creation");
    if (!eglMakeCurrent(d, EGL_NO_SURFACE, EGL_NO_SURFACE, context)) fail("surfaceless context binding");
    const char *renderer = (const char *)glGetString(GL_RENDERER);
    const char *vendor = (const char *)glGetString(GL_VENDOR);
    if (!renderer || !vendor) fail("GL renderer query");
    printf("GL_VENDOR=%s\nGL_RENDERER=%s\n", vendor, renderer);
    PFNEGLQUERYDISPLAYATTRIBEXTPROC query = (void *)eglGetProcAddress("eglQueryDisplayAttribEXT");
    PFNEGLQUERYDEVICESTRINGEXTPROC device_string = (void *)eglGetProcAddress("eglQueryDeviceStringEXT");
    EGLAttrib device;
    if (query && device_string && query(d, EGL_DEVICE_EXT, &device)) {
        const char *node = device_string((EGLDeviceEXT)device, EGL_DRM_RENDER_NODE_FILE_EXT);
        if (node) printf("EGL_RENDER_NODE=%s\n", node);
    }
    /* Exercise GPU rendering into a local texture, not only a driver string. */
    GLuint tex, fb;
    glGenTextures(1, &tex); glBindTexture(GL_TEXTURE_2D, tex);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 16, 16, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
    glGenFramebuffers(1, &fb); glBindFramebuffer(GL_FRAMEBUFFER, fb);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex, 0);
    if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) return 2;
    glClearColor(1, 0, 0, 1); glClear(GL_COLOR_BUFFER_BIT);
    unsigned char pixel[4] = {0};
    glReadPixels(0, 0, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, pixel);
    int passed = glGetError() == GL_NO_ERROR && pixel[0] == 255 && pixel[1] == 0 && pixel[2] == 0 && pixel[3] == 255;
    printf("GPU_PIXEL_CHECK=%s\n", passed ? "pass" : "fail");
    glDeleteFramebuffers(1, &fb); glDeleteTextures(1, &tex);
    eglMakeCurrent(d, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    eglDestroyContext(d, context); eglTerminate(d); wl_display_disconnect(wl);
    return passed ? 0 : 2;
}
