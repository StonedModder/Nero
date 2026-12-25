"""Offline build of the Nero SDL2 application. No installation or device access."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
INPUTS = ('native/nero.h', 'native/nero.c', 'demo/prospero.c', 'demo/build_prospero.py')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(sdk, destination):
    sdk = sdk.resolve(strict=True)
    sdl = sdk / 'sdl2-ps5'
    gl = sdk / 'ps5-opengl-sdk-1.0.2/sdk'
    cc = sdk / 'ps5-payload-sdk/bin/prospero-clang'
    libs = [sdl / 'lib/libSDL2.a', gl / 'lib/libPS5OpenGLCore33.a']
    for path in [cc, *libs]:
        if not path.is_file():
            raise SystemExit(f'Missing development component: {path.name}')
    dest = destination.resolve(strict=True)
    if dest.is_relative_to(ROOT) or dest.is_relative_to(sdk):
        raise SystemExit('Choose a separate output folder outside the source and SDK.')
    out = Path(tempfile.mkdtemp(prefix='nero-', dir=dest))
    env = {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C', 'TMPDIR': str(out), 'HOME': str(out)}

    def run(*args):
        return subprocess.run(args, check=True, cwd=out, env=env, text=True,
                              stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, timeout=120).stdout

    version = run(cc, '--version')
    if 'Target: x86_64-sie-ps5' not in version:
        raise SystemExit('Expected the PS5 compiler. No desktop fallback.')
    inputs = {name: sha(ROOT / name) for name in INPUTS}
    deps = {lib.name: sha(lib) for lib in [*libs, gl / 'lib/libSceAgc.so', gl / 'lib/libSceAgcDriver.so', cc]}
    identity = hashlib.sha256(json.dumps([inputs, deps, version.splitlines()[0]],
                                         sort_keys=True).encode()).hexdigest()[:16]
    binary = out / 'nero.elf'
    run(cc, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wl,--build-id=sha1',
        '-Wl,--strip-debug',
        f'-DNERO_BUILD="{identity}"', '-DNERO_G19=1', '-DNERO_DISPLAY_TAG=1', '-I', gl / 'include',
        '-I', sdl / 'include/SDL2', '-I', sdl / 'include',
        ROOT / 'native/nero.c', ROOT / 'demo/prospero.c', '-o', binary,
        libs[0], '-lScePad', '-lSceUserService', libs[1], gl / 'lib/libSceAgc.so',
        gl / 'lib/libSceAgcDriver.so', '-lSceVideoOut', '-lkernel_web', '-lSceSystemService',
        '-lc++', '-lc++abi', '-lunwind')
    header = run('readelf', '-h', binary)
    syms = run('nm', '--defined-only', binary)
    entry = re.search(r'Entry point address:\s+(0x[0-9a-fA-F]+)', header)
    start = re.search(r'^([0-9a-fA-F]+) T _start$', syms, re.M)
    if not entry or not start or int(entry[1], 16) != int(start[1], 16):
        raise SystemExit('Startup address does not match the program entry point.')
    required = ['main', 'nero_action', 'nero_render', 'SDL_GameControllerOpen',
                'SDL_GL_CreateContext', 'glTexSubImage2D', 'glBlitFramebuffer', 'SDL_GL_SwapWindow']
    missing = [s for s in required if not re.search(r' [Tt] ' + s + '$', syms, re.M)]
    if missing or 'X86-64' not in header or not re.search(r'Type:\s+(DYN|EXEC)', header):
        raise SystemExit(f'Unexpected program format or missing definitions: {missing}')
    if identity.encode() not in binary.read_bytes() or any(sha(ROOT / k) != v for k, v in inputs.items()):
        raise SystemExit('Build identity or source changed. Repeat in a clean folder.')
    meta = dict(build=identity, sha256=sha(binary), target='x86_64-sie-ps5',
                sources=inputs, libraries=deps, definitions=required, compiler=version.splitlines()[0],
                classification='cross-linked; not installed or run on a console')
    (out / 'build.json').write_text(json.dumps(meta, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(meta, file=os.fspath(binary))))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sdk-dir', type=Path, required=True, help='Trusted local PS5 development libraries')
    parser.add_argument('--out', type=Path, required=True, help='Existing private build folder')
    args = parser.parse_args()
    build(args.sdk_dir, args.out)