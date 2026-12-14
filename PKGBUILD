# Maintainer: archctl maintainers <maintainers@archctl.invalid>
# SPDX-License-Identifier: GPL-2.0-only
#
# Build from a checkout (the source tarball is produced locally so this file
# never lies about a release URL that does not exist yet):
#   git archive --format=tar.gz --prefix=archctl-$pkgver/ -o archctl-$pkgver.tar.gz HEAD
#   makepkg -si
#
# Before an AUR upload:
#   1. Replace source=() with the real release tarball URL.
#   2. Run `updpkgsums` and commit the real sha256sums.
#   3. Regenerate .SRCINFO: `makepkg --printsrcinfo > .SRCINFO`.
#
# Why a template instead of a fake URL: a PKGBUILD that 404s is not packaging,
# it is performance art. Everything below is real and buildable today.

pkgname=archctl
pkgver=0.3.0
pkgrel=1
pkgdesc="Arch Linux system control centre: pacman repo management, mirror ranking and sysctl tweaks with a curses TUI"
arch=('any')
url="https://github.com/nsomnia/archctl-chad-arch-control-center"
license=('GPL-2.0-only')
depends=('python')
makedepends=('python-build' 'python-installer' 'python-setuptools' 'python-wheel')
source=("archctl-$pkgver.tar.gz")
sha256sums=('SKIP')  # local build; run updpkgsums before an AUR release

build() {
    cd "$srcdir/archctl-$pkgver"
    python -m build --wheel --no-isolation
}

package() {
    cd "$srcdir/archctl-$pkgver"
    python -m installer --destdir="$pkgdir" dist/*.whl
    install -Dm644 man/archctl.1 "$pkgdir/usr/share/man/man1/archctl.1"
    install -Dm644 LICENSE "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
    install -Dm644 README.md "$pkgdir/usr/share/doc/$pkgname/README.md"
    install -Dm644 CHANGELOG.md "$pkgdir/usr/share/doc/$pkgname/CHANGELOG.md"
}
