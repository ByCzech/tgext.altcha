#!/bin/sh
# Create an unmodified upstream tarball from a committed source tree.
# No network access; do not replace an existing upstream orig archive.
set -eu

root=$(git rev-parse --show-toplevel)
cd "$root"
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    echo "Commit tracked changes before creating the orig tarball." >&2
    exit 1
fi

source=$(dpkg-parsechangelog -SSource)
version=$(dpkg-parsechangelog -SVersion)
version=${version#*:}
case "$version" in
    *-*) upstream=${version%-*} ;;
    *) echo "A non-native Debian version with a revision is required." >&2; exit 1 ;;
esac
output=${1:-..}
mkdir -p "$output"
output=$(cd "$output" && pwd)
archive="$output/${source}_${upstream}.orig.tar.xz"
if [ -e "$archive" ] || [ -L "$archive" ]; then
    echo "Refusing to overwrite $archive" >&2
    exit 1
fi

tmp=$(mktemp -d "$output/.tgext-altcha-orig.XXXXXX")
trap 'rm -rf "$tmp"' EXIT HUP INT TERM
git archive --format=tar --prefix="$source-$upstream/" -o "$tmp/source.tar" HEAD -- . ':(exclude)debian'
xz -T1 -6 -c "$tmp/source.tar" > "$tmp/source.tar.xz"
chmod 644 "$tmp/source.tar.xz"
# Link atomically and without replacing an already existing archive.
ln "$tmp/source.tar.xz" "$archive"
printf '%s\n' "$archive"
