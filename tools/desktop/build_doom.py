"""Собрать отдельный WASM-порт doomgeneric. WAD пользователя в пакет не включается."""
from pathlib import Path
import re
import subprocess
import shutil
import os

root=Path(__file__).resolve().parents[2]
sdk=Path(os.environ['DIMO_WASI_SDK']) if os.environ.get('DIMO_WASI_SDK') else root/'third_party/wasi-sdk'
if not sdk.is_dir() and os.environ.get('LOCALAPPDATA'):
    sdk=Path(os.environ['LOCALAPPDATA'])/'Dimobox/Tools/wasi-sdk-34'
source=root/'third_party/doomgeneric/doomgeneric'
out=root/'build/desktop-doom'
out.mkdir(parents=True,exist_ok=True)
makefile=(source/'Makefile').read_text()
names=re.search(r'^SRC_DOOM = (.*)$',makefile,re.M).group(1).split()
files=[source/(n[:-2]+'.c') for n in names if n!='doomgeneric_xlib.o']
cmd=[str(sdk/'bin/clang.exe'),'--sysroot='+str(sdk/'share/wasi-sysroot'),'-O2','-mexec-model=reactor','-ffile-prefix-map='+str(root)+'=.',
     '-DNORMALUNIX','-DLINUX','-DSNDSERV','-D_DEFAULT_SOURCE','-DDOOMGENERIC_RESX=320','-DDOOMGENERIC_RESY=200',
     '-I'+str(source),'-Wno-incompatible-function-pointer-types','-Wno-int-conversion',
     *map(str,files),str(root/'guest/desktop/doom/bridge.c'),'-lm',
     '-Wl,--export=dimo_init','-Wl,--export=dimo_frame','-Wl,--export=dimo_key','-Wl,--export=dimo_pixels',
     '-Wl,--initial-memory=16777216','-Wl,--max-memory=67108864',
     '-o',str(out/'doom.wasm')]
subprocess.run(cmd,check=True)
shutil.copy2(root/'guest/desktop/doom/doom.dapp',out/'doom.dapp')
shutil.copy2(root/'third_party/doomgeneric/LICENSE',out/'LICENSE-Doom.txt')
print(out/'doom.wasm')
