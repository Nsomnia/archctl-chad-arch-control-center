#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""archctl executable shim.

The implementation used to live in this one glorious megalith file. It now
lives in the `archctl/` package, split into verbose little modules that a
mere mortal (or an LLM on its third coffee) can navigate. This shim stays at
the repo root so `./archctl-main.py ...` keeps working exactly as before --
muscle memory is sacred. Try `--usage` first; `--help` if you're feeling
operatic.
"""

from archctl.cli_command_line_interface.command_line_argument_parser_and_program_entrypoint import main

if __name__ == "__main__":
    raise SystemExit(main())
