FROM archlinux:base-devel@sha256:949ecb1661609ab7e8f6854ba03efd62792e7a796313738e94b040c095c20d91
RUN pacman -Syu --noconfirm --needed \
    kwin extra-cmake-modules kdoctools ninja git cmake pkgconf \
    wayland-protocols plasma-wayland-protocols vulkan-headers xorg-xwayland \
    && pacman -Scc --noconfirm
WORKDIR /build
