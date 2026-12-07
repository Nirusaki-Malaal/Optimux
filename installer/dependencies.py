"""Cheap userspace prerequisite checks, before downloads or compilation."""
import importlib.util
import shutil
import subprocess


def missing(component, query=subprocess.run, which=shutil.which):
    tools = {'control': ('cargo','rustc','cc','pkg-config'),
             'niri': ('git','cargo','rustc','cc','pkg-config'),
             'kwin': ('git','cmake','ninja','c++','pkg-config','patchelf','setcap')}[component]
    issues = ['Missing build tool: '+name for name in tools if not which(name)]
    packages = {'control': ('x11','xres'),
                'niri': ('wayland-client','libinput','xkbcommon','dbus-1','libseat','libpipewire-0.3','pango','cairo','libdisplay-info'),
                'kwin': ()}[component]
    if which('pkg-config'):
        for package in packages:
            try:
                if query(['pkg-config','--exists',package],capture_output=True,timeout=5).returncode:
                    issues.append('Missing development package: '+package)
            except (OSError,subprocess.SubprocessError) as error:
                issues.append('Cannot check '+package+': '+str(error))
    if component == 'control' and importlib.util.find_spec('ensurepip') is None:
        issues.append('Python venv/pip support is missing')
    return issues


def packages(component, query=subprocess.run, which=shutil.which):
    tool_packages={'cargo':'rust','rustc':'rust','cc':'base-devel','c++':'base-devel','make':'base-devel',
        'git':'git','pkg-config':'pkgconf','cmake':'cmake','ninja':'ninja','patchelf':'patchelf','setcap':'libcap',
        'dkms':'dkms','readelf':'binutils','mkinitcpio':'mkinitcpio'}
    tools={'control':('cargo','rustc','cc','pkg-config'),'niri':('git','cargo','rustc','cc','pkg-config'),
        'kwin':('git','cmake','ninja','c++','pkg-config','patchelf','setcap'),
        'modules':('dkms','make','git','readelf','mkinitcpio')}[component]
    needed={tool_packages[t] for t in tools if not which(t)}
    pkg={'x11':'libx11','xres':'libxres','wayland-client':'wayland','libinput':'libinput',
         'xkbcommon':'libxkbcommon','dbus-1':'dbus','libseat':'seatd','libpipewire-0.3':'pipewire',
         'openssl':'openssl','fontconfig':'fontconfig','freetype2':'freetype2','vulkan':'vulkan-headers',
         'pango':'pango','cairo':'cairo','libdisplay-info':'libdisplay-info'}
    wanted={'control':('x11','xres','wayland-client','xkbcommon','openssl','fontconfig','freetype2','vulkan'),'niri':tuple(k for k in pkg if k not in ('x11','xres','openssl','fontconfig','freetype2','vulkan')),'kwin':(),'modules':()}[component]
    for name in wanted:
        if not which('pkg-config') or query(['pkg-config','--exists',name],capture_output=True,timeout=5).returncode:
            needed.add(pkg[name])
    if component=='kwin':
        for name in ('extra-cmake-modules','kdoctools','wayland-protocols','plasma-wayland-protocols','vulkan-headers','xorg-xwayland'):
            if query(['pacman','-Q',name],capture_output=True,timeout=5).returncode:needed.add(name)
    return sorted(needed)
