"""Cheap userspace prerequisite checks, before downloads or compilation."""
import importlib.util
import shutil
import subprocess
import host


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
    manager=host.manager(which)
    tool_packages={'cargo':'rust','rustc':'rust','cc':'base-devel','c++':'base-devel','make':'base-devel',
        'git':'git','pkg-config':'pkgconf','cmake':'cmake','ninja':'ninja','patchelf':'patchelf','setcap':'libcap',
        'dkms':'dkms','readelf':'binutils','mkinitcpio':'mkinitcpio'}
    if manager=='dnf':tool_packages.update(cargo='cargo',rustc='rust',cc='gcc',**{'c++':'gcc-c++','make':'make','pkg-config':'pkgconf-pkg-config','ninja':'ninja-build'})
    elif manager=='apt-get':tool_packages.update(cargo='cargo',rustc='rustc',cc='build-essential',**{'c++':'build-essential','make':'make','pkg-config':'pkg-config','ninja':'ninja-build','setcap':'libcap2-bin'})
    tools={'control':('cargo','rustc','cc','pkg-config'),'niri':('git','cargo','rustc','cc','pkg-config'),
        'kwin':('git','cmake','ninja','c++','pkg-config','patchelf','setcap'),
        'modules':('dkms','make','git','readelf')}[component]
    needed={tool_packages[t] for t in tools if not which(t)}
    if component=='modules' and not host.boot_tool(which):needed.add('mkinitcpio' if manager=='pacman' else 'dracut')
    pkg={'x11':'libx11','xres':'libxres','wayland-client':'wayland','libinput':'libinput',
         'xkbcommon':'libxkbcommon','dbus-1':'dbus','libseat':'seatd','libpipewire-0.3':'pipewire',
         'openssl':'openssl','fontconfig':'fontconfig','freetype2':'freetype2','vulkan':'vulkan-headers',
         'pango':'pango','cairo':'cairo','libdisplay-info':'libdisplay-info'}
    wanted={'control':('x11','xres','wayland-client','xkbcommon','openssl','fontconfig','freetype2','vulkan'),'niri':tuple(k for k in pkg if k not in ('x11','xres','openssl','fontconfig','freetype2','vulkan')),'kwin':(),'modules':()}[component]
    rpm={'x11':'libX11-devel','xres':'libXres-devel','wayland-client':'wayland-devel','libinput':'libinput-devel',
         'xkbcommon':'libxkbcommon-devel','dbus-1':'dbus-devel','libseat':'libseat-devel','libpipewire-0.3':'pipewire-devel',
         'openssl':'openssl-devel','fontconfig':'fontconfig-devel','freetype2':'freetype-devel','vulkan':'vulkan-headers',
         'pango':'pango-devel','cairo':'cairo-devel','libdisplay-info':'libdisplay-info-devel'}
    deb={'x11':'libx11-dev','xres':'libxres-dev','wayland-client':'libwayland-dev','libinput':'libinput-dev',
         'xkbcommon':'libxkbcommon-dev','dbus-1':'libdbus-1-dev','libseat':'libseat-dev','libpipewire-0.3':'libpipewire-0.3-dev',
         'openssl':'libssl-dev','fontconfig':'libfontconfig-dev','freetype2':'libfreetype-dev','vulkan':'libvulkan-dev',
         'pango':'libpango1.0-dev','cairo':'libcairo2-dev','libdisplay-info':'libdisplay-info-dev'}
    mapping=rpm if manager=='dnf' else deb if manager=='apt-get' else pkg
    for name in wanted:
        if not which('pkg-config') or query(['pkg-config','--exists',name],capture_output=True,timeout=5).returncode:
            needed.add(mapping[name])
    if component=='kwin':
        extra=('extra-cmake-modules','kdoctools','wayland-protocols','plasma-wayland-protocols','vulkan-headers','xorg-xwayland')
        if manager=='dnf':extra=('extra-cmake-modules','kf6-kdoctools-devel','wayland-protocols-devel','plasma-wayland-protocols','vulkan-headers','xorg-x11-server-Xwayland')
        elif manager=='apt-get':extra=('extra-cmake-modules','libkf6doctools-dev','wayland-protocols','plasma-wayland-protocols','libvulkan-dev','xwayland')
        for name in extra:
            command=['rpm','-q',name] if manager=='dnf' else ['dpkg-query','-W',name] if manager=='apt-get' else ['pacman','-Q',name]
            if query(command,capture_output=True,timeout=5).returncode:needed.add(name)
    return sorted(needed)
