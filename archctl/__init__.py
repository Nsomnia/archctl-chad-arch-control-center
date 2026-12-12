# SPDX-License-Identifier: GPL-2.0-only
"""archctl -- Arch Linux system control & performance-tuning TUI suite.

"Talk is cheap. Show me the PKGBUILD." -- Linus Torvalds (if he ran btwOS)

Start with `archctl --help` (the full guided tour) or `archctl --usage`
(the pocket-sized version). Developers, human or otherwise: read
docs/developer-guide-for-humans-and-llms.md before touching anything.
"""

from archctl.core_configuration_logging_and_paths.application_constants import APP_NAME, APP_VERSION

__all__ = ["APP_NAME", "APP_VERSION"]
