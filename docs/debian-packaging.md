Debian packaging of tgext.altcha
================================

The source package is tgext.altcha (3.0 (quilt)); it produces the
architecture-independent binary package python3-tgext.altcha. The package
targets the maintainer's Debian 13 archive with its dotted package names.

Build from a committed checkout with the appropriate APT archive enabled.
The maintainer uses debuild from devscripts, with its Lintian checks:

    sudo apt-get build-dep .
    debian/create-orig-tar.sh
    debuild -sa

The first command installs the build dependencies, including the test
dependencies. The helper creates ../tgext.altcha_0.0.1.orig.tar.xz for the
initial upstream version, using git archive of HEAD without debian/.
It requires a clean tracked tree, ignores untracked files and refuses
to overwrite an existing archive. Keep the same orig archive for
Debian-only revisions; if upstream content changes, assign a new upstream
version rather than replacing an already distributed orig archive.

debuild invokes the standard Debian build tools and uses the maintainer's
configured signing key (override with -kKEYID as necessary). It builds the
.deb together with the source package (.dsc, .orig.tar.xz and
.debian.tar.xz), .changes and .buildinfo. For an unsigned local build use
debuild -us -uc -sa; for a source-only build use debuild -S -sa.
The lower-level alternative for a full build is dpkg-buildpackage -F -sa.
Sign and publish the APT repository metadata according to the archive's
usual procedures.

The source package includes the original upstream ALTCHA 3.9.0 bundled
distribution, its pinned provenance and the separate component license
notices (see tgext/altcha/public/js/altcha-notices/README.md). It does not
rebuild that JavaScript or its embedded WASM from upstream TypeScript/C
sources. The pinned upstream source and npm dependency versions are
documented for a separate upstream asset refresh. Neither the Debian
build nor the ordinary local test suite downloads build dependencies,
JavaScript or browser executables. This is packaging for the maintainer's
archive, not a claim of compliance with official Debian archive policies
about rebuilding bundled JavaScript from source.

The build uses debhelper 13, dh-python and pybuild's PEP 517 plugin.
The runtime dependencies are explicit to preserve local Debian package
names and minimum versions. TW2 core and forms are suggested, not required;
the dynamic forms package is not needed. The normal build runs the existing
unit/integration tests, including optional TW2, Node.js and Gevent checks.
DEB_BUILD_OPTIONS=nocheck (and the nocheck build profile when resolving
dependencies) may be used for an intentionally untested build.

A temporary sitecustomize.py in the pybuild test directory makes the
newly built tgext.altcha visible even if a separately installed legacy
tgext/__init__.py masks the PEP 420 namespace. This bootstrap is only
for tests and is removed before installation; no shared tgext initializer
is installed by the package.

After building, test the installed package in a clean Debian 13 testbed
with access to the same dependency archive. The two debian/tests entries
are independent autopkgtests: installed-core exercises the resources and
real TG2 WSGI core scenarios without requiring TW2; installed-tw2 adds
the optional TW2 packages and Kajiki. Both deliberately import the installed
package instead of the checkout. For example, after installing the .deb
(and the suggested packages and python3-kajiki for the optional test),
the same scripts can be run manually from the source root:

    testdir=$(mktemp -d)
    AUTOPKGTEST_TMP="$testdir" debian/tests/installed-core
    AUTOPKGTEST_TMP="$testdir" debian/tests/installed-tw2
    rmdir "$testdir"

For release qualification also follow docs/uwsgi-qualification.md and
docs/pow-benchmark.md. Browser automation and live uWSGI server tests
are deliberately outside the ordinary Debian package build.
