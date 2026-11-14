# Changelog

This file lists what changes for users in each release.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

<!--
Add each change users will notice, under a heading such as ### Added, ### Changed or ### Fixed.
Say what changes for them, not how or why it was done.
Say what they must do to upgrade, if anything.
Put a breaking change first under its heading, starting with "Breaking:".
-->

### Changed

- Breaking: the package imports as `greenrobin_stocks`, with its functions at the top
  level. Replace `import robin_stocks.robinhood as rh` with `import greenrobin_stocks as rh`.
- Breaking: Python 3.13 or later is required.
- Breaking: `requests` is the only dependency installed with the package. Install `pyotp`,
  `python-dotenv` or `cryptography` yourself if your code uses them.

### Removed

- Breaking: the TD Ameritrade (`robin_stocks.tda`) and Gemini (`robin_stocks.gemini`) modules.
- Breaking: the package's `__author__`, `__email__` and `__license__` attributes. The
  installed distribution's metadata (`importlib.metadata`) holds the author and license.

[Unreleased]: https://github.com/Jartan-LLC/greenrobin-stocks/commits/main
