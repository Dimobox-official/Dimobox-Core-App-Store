"""Сборка отдельного Quake 1 для WASI. Игровые PAK не включаются."""
from pathlib import Path
import re,subprocess,shutil,os
root=Path(__file__).resolve().parents[2]
sdk=Path(os.environ['DIMO_WASI_SDK']) if os.environ.get('DIMO_WASI_SDK') else root/'third_party/wasi-sdk'
if not sdk.is_dir() and os.environ.get('LOCALAPPDATA'):
    sdk=Path(os.environ['LOCALAPPDATA'])/'Dimobox/Tools/wasi-sdk-34'
source=root/'third_party/quakegeneric'
out=root/'build/desktop-quake'
out.mkdir(parents=True,exist_ok=True)
cmake=(source/'CMakeLists.txt').read_text()
block=cmake.split('set(QUAKEGENERIC_SOURCES',1)[1].split(')',1)[0]
files=[source/'source'/n for n in re.findall(r'/source/([\w]+\.c)',block)]
# Диагностика раннего запуска включается отдельно, исходник поставщика не меняется.
import os
if os.environ.get('DIMO_QUAKE_DEBUG'):
    original=source/'source/host.c'
    content=original.read_text()
    before,body=content.split('void Host_Init (quakeparms_t *parms)',1)
    for call in ('Memory_Init','Cbuf_Init','Cmd_Init','V_Init','Chase_Init','Host_InitVCR','COM_Init','Host_InitLocal','W_LoadWadFile','Key_Init','Con_Init','M_Init','PR_Init','Mod_Init','NET_Init','SV_Init','VID_Init','Draw_Init','SCR_Init','R_Init','CL_Init'):
        body=re.sub(r'(?m)^(\s*)('+call+r'\s*\()',lambda m:m[1]+'printf("INIT '+call+'\\n"); '+m[2],body)
    body=body.replace('{\n', '{\nprintf("ENTER HOST argc=%d argv=%p mem=%p size=%d\\n",parms->argc,parms->argv,parms->membase,parms->memsize);\n',1)
    body=body.replace('host_parms = *parms;', 'printf("COPY PARAMS\\n");host_parms = *parms;printf("COPIED\\n");')
    body=re.sub(r'(printf\([^;]*;)',r'\1fflush(stdout);',body)
    debug=out/'host-debug.c'
    debug.write_text(before+'void Host_Init (quakeparms_t *parms)'+body)
    files=[debug if f.name=='host.c' else f for f in files]
cmd=[str(sdk/'bin/clang.exe'),'--sysroot='+str(sdk/'share/wasi-sysroot'),'-O2','-mexec-model=reactor','-ffile-prefix-map='+str(root)+'=.',
     '-D_DEFAULT_SOURCE','-I'+str(root/'guest/desktop/quake/compat'),'-I'+str(source/'source'),'-Wno-incompatible-function-pointer-types','-Wno-int-conversion',
     *map(str,files),str(root/'guest/desktop/quake/bridge.c'),'-lm',
     *['-Wl,--export='+s for s in ('dimo_init','dimo_frame','dimo_key','dimo_pixels','dimo_width','dimo_height')],
     '-Wl,-z,stack-size=2097152','-Wl,--initial-memory=16777216','-Wl,--max-memory=67108864','-o',str(out/'quake.wasm')]
subprocess.run(cmd,check=True)
shutil.copy2(root/'guest/desktop/quake/quake.dapp',out/'quake.dapp')
shutil.copy2(source/'LICENSE',out/'LICENSE-Quake.txt')
print(out/'quake.wasm')
