# Support contract

What greenrobin-stocks promises about Python versions, platforms, fixes, deprecations and
type-only changes. Semantic versioning covers the public names, as the API convention's
[N-7](api-convention.md#n-7-public-names-are-the-exported-ones) defines them. From 4.0.0 on,
a minor or patch release doesn't break a public signature. CI compares the exported names, the
client methods' signatures and the constructors of `UnknownSymbol`, `NoPrice` and
`UnknownContract`, which callers build for test doubles, with the last release's; the
constructors of the exported exceptions, models and streams are private (N-7);
[CONTRIBUTING.md](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/CONTRIBUTING.md#conventions)
says what the check skips. An exception's message and its notes (`__notes__`) aren't covered and
may change in any release: match on the exception's class and attributes, such as `status` and
`ref_id`, not on its text.

## Python versions

greenrobin-stocks supports Python 3.11, 3.12, 3.13 and 3.14.

A Python version stays supported until its CPython end of life. After that date, a minor or
major release may drop it; a patch release never does. The changelog announces the drop, and
the release raises `requires-python`, so an installer running the dropped version keeps
resolving the last release that supported it.

## Operating systems

greenrobin-stocks is pure Python and is tested on Linux, the only platform it makes a promise
about. It is expected to work on any operating system those Python versions and PyNaCl run on.
Its only compiled dependencies are PyNaCl, which signs the official Crypto Trading API's
requests, and PyNaCl's own dependency cffi.

## Which versions get fixes

Only the latest major version gets fixes, bug and security fixes alike, each in a new release of
its latest minor version. No fix is backported to an earlier minor or major version, the 3.x
line included.

## Deprecations

A deprecated public name emits `DeprecationWarning` for at least one minor release, and is
removed only in a major release.

This rule applies from 4.0.0 on. 4.0.0 itself renames and removes names without deprecated
aliases; the [migration guide](migrating.md) lists each of those changes.

## Type-only changes

A change to the type annotations of a public name that leaves its runtime behaviour unchanged is
not a breaking change: it may ship in a minor release, and a correction of a wrong annotation in
a patch release. A change that alters runtime behaviour as well is judged by its runtime effect,
under the usual semantic-versioning rules.

If new type-check errors would fail your CI, pin the minor version, for example
`greenrobin-stocks>=4.1,<4.2`. A pinned minor version gets no fixes once a newer minor version
is out ([Which versions get fixes](#which-versions-get-fixes)), so raise the pin to get them.
