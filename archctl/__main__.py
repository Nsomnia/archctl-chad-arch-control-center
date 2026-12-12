# SPDX-License-Identifier: GPL-2.0-only
"""Allow `python3 -m archctl ...` as an alternative to the archctl executable."""

from archctl.cli_command_line_interface.command_line_argument_parser_and_program_entrypoint import main

if __name__ == "__main__":
    raise SystemExit(main())
