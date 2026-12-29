"""Identify a supported CPython, without modifying it."""
import platform
import struct
import sys
import sysconfig

def supported_runtime(version, implementation, bits, machine, gil_disabled=False, minor=None):
    return (tuple(version[:2]) in ((3, 11), (3, 12), (3, 13))
            and (minor is None or version[1] == minor)
            and implementation == "CPython" and bits == 64
            and machine.lower() in ("amd64", "x86_64")
            and not gil_disabled)

def main():
    minor = int(sys.argv[1]) if len(sys.argv) > 1 else None
    valid = supported_runtime(sys.version_info, platform.python_implementation(),
                              struct.calcsize("P") * 8, platform.machine(),
                              bool(sysconfig.get_config_var("Py_GIL_DISABLED")), minor)
    version = ".".join(map(str, sys.version_info[:3]))
    if not valid:
        print(f"Unsupported runtime: {version}. Requires regular CPython 3.13/3.12/3.11 x64.")
        return 1
    print(f"Using CPython {version} x64: {sys.executable}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
