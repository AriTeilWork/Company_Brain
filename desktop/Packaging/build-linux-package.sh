#!/bin/sh
set -eu
umask 022

version=$1
binary=$2
output=$3
packaging_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
application_id=io.github.ariteilwork.CompanyBrain
work_dir=$(mktemp -d)
trap 'rm -rf -- "$work_dir"' EXIT
package="$work_dir/package"

install -d "$package/DEBIAN"
install -Dm755 "$binary" "$package/usr/bin/company-brain"
install -Dm644 "$packaging_dir/$application_id.desktop" "$package/usr/share/applications/$application_id.desktop"
install -Dm644 "$packaging_dir/../../web/src/assets/company-brain.svg" \
    "$package/usr/share/icons/hicolor/scalable/apps/$application_id.svg"

cat > "$package/DEBIAN/control" <<EOF
Package: company-brain-desktop
Version: $version
Architecture: amd64
Maintainer: Company Brain <118675580+AriTeilWork@users.noreply.github.com>
Section: office
Priority: optional
Depends: ca-certificates, libc6, libgcc-s1, libgssapi-krb5-2, libicu74 | libicu78 | libicu76 | libicu72 | libicu70, libssl3t64 | libssl3, libstdc++6, tzdata, zlib1g, libfontconfig1, libgl1, libice6, libsm6, libx11-6, libxcursor1, libxext6, libxfixes3, libxi6, libxrandr2, libxrender1
Description: Company Brain desktop support workspace
 Manage customer and device records, browse support guides, and ask questions
 against the Company Brain gateway.
EOF

dpkg-deb --root-owner-group --build "$package" "$output"
