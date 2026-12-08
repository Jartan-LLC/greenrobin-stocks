# Support contract

This page states what greenrobin-stocks promises about type-only changes, the Python versions
it supports, which versions get fixes, and how it deprecates a public name. Semantic versioning
covers the public names, as the API convention's
[N-7](api-convention.md#n-7-public-names-are-the-exported-ones) defines them.

## Type-only changes

A change to the type annotations of a public name that leaves its runtime behaviour unchanged is
not a breaking change. It may ship in a minor release, and a correction of a wrong annotation may
ship in a patch release. If new type-check errors would fail your CI, pin the minor version, for
example `greenrobin-stocks>=4.1,<4.2`. A pinned minor version gets no fixes once a newer minor
version is out ([Which versions get fixes](#which-versions-get-fixes)): raise the pin to get them.

A change that alters runtime behaviour as well as an annotation is not type-only: it is judged
by its runtime effect, under the usual semantic-versioning rules.

## Python versions

greenrobin-stocks supports Python 3.11, 3.12, 3.13 and 3.14. The lowest is the one the package
declares in `requires-python` (`>=3.11`).

greenrobin-stocks is pure Python and is tested on Linux. Its only compiled dependencies are
PyNaCl, which signs the official Crypto Trading API's requests, and PyNaCl's own dependency cffi.
It is expected to work on any operating system those Python versions and PyNaCl run on, but makes
no promise about any platform other than Linux.

A Python version stays supported until its CPython end of life. After that date, a minor or major
release may drop it; a patch release never does. The changelog announces the drop, and the
release raises `requires-python`, so an installer running the dropped version keeps resolving
the last release that supported it.

## Which versions get fixes

Only the latest major version gets fixes, bug and security fixes alike. Each fix ships in a new
release of that major version's latest minor version. No fix is backported to an earlier minor
or major version, the 3.x line included.

## Deprecations

A deprecated public name emits `DeprecationWarning` for at least one minor release, and is
removed only in a major release.

This rule applies from 4.0.0 on. 4.0.0 itself renames and removes names without deprecated
aliases, and the [migration guide](migrating.md) lists each of those changes.
