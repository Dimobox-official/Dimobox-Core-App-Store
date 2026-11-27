"""Проверка недоверенного ZIP без исполнения кода, публикация только владельцем."""
import hashlib,ipaddress,json,os,re,socket,subprocess,tempfile,urllib.request,urllib.parse,zipfile
from pathlib import Path

REPO=os.environ.get('REPO','')
ISSUE=os.environ.get('ISSUE','')
def gh(*args, input=None):
    return subprocess.check_output(['gh',*args],input=input,text=True)
def api(path): return json.loads(gh('api',path))
def label(name,add=True):
    gh('issue','edit',ISSUE,'--repo',REPO,'--add-label' if add else '--remove-label',name)
def comment(text):
    gh('api',f'repos/{REPO}/issues/{ISSUE}/comments','--method','POST','--input','-',input=json.dumps({'body':text}))
def safe(path):
    return isinstance(path,str) and 0<len(path)<=200 and all(re.fullmatch(r'[A-Za-z0-9._ -]+',p) and p not in ('.','..') and not p.endswith(('.', ' ')) for p in path.split('/'))

def public(url):
    u=urllib.parse.urlsplit(url)
    if u.scheme!='https' or u.username or u.password or u.port not in (None,443) or not u.hostname:
        raise ValueError('Нужна публичная ссылка HTTPS без пароля')
    addresses=socket.getaddrinfo(u.hostname,443,type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError('Локальные адреса запрещены')
class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        public(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)
def download(url,target):
    public(url)
    size=0;digest=hashlib.sha256()
    with urllib.request.build_opener(Redirect()).open(urllib.request.Request(url,headers={'User-Agent':'DimoboxStoreCheck/1.0'}),timeout=30) as response, target.open('wb') as output:
        while True:
            data=response.read(65536)
            if not data:break
            size+=len(data)
            if size>512*1024*1024:raise ValueError('ZIP больше 512 МиБ')
            output.write(data);digest.update(data)
    return digest.hexdigest()

def unpack(archive,folder):
    total=0;names=set()
    with zipfile.ZipFile(archive) as z:
        if len(z.infolist())>128:raise ValueError('Слишком много записей ZIP')
        for info in z.infolist():
            name=info.filename.rstrip('/')
            if not safe(name) or name.lower() in names or info.flag_bits&1 or (info.external_attr>>16)&0o170000==0o120000:
                raise ValueError('Опасный путь, ссылка, повтор или шифрование ZIP')
            names.add(name.lower())
            total+=info.file_size
            if total>512*1024*1024 or info.file_size>512*1024*1024:raise ValueError('Распакованный пакет слишком большой')
            if info.is_dir():continue
            target=folder/name;target.parent.mkdir(parents=True,exist_ok=True)
            with z.open(info) as source,target.open('wb') as output:
                while data:=source.read(65536):output.write(data)
    manifest=folder/'manifest.json'
    if not manifest.is_file() or manifest.stat().st_size>65536:raise ValueError('Нет manifest.json или он слишком большой')
    m=json.loads(manifest.read_text(encoding='utf-8-sig'))
    if not re.fullmatch(r'[a-z0-9-]{3,40}',m['id']) or not re.fullmatch(r'[a-zA-Z0-9._-]{1,32}',m['version']):raise ValueError('Неверный ID или версия')
    for field,limit in [('title',256),('license',256),('description_ru',2048)]:
        if not isinstance(m.get(field),str) or not 0<len(m[field].encode())<=limit:raise ValueError('Неверное поле '+field)
    kind=m.get('type','app');entry=m['entry'];files=m['files']
    if kind not in ('app','iso') or not isinstance(files,list) or not 0<len(files)<=64 or len(set(files))!=len(files):raise ValueError('Неверный список файлов')
    if entry not in files or not entry.lower().endswith('.dapp' if kind=='app' else '.iso'):raise ValueError('Неверный файл запуска')
    if kind=='iso' and len(files)!=1:raise ValueError('ISO должен быть отдельным файлом')
    flags=[]
    for name in files:
        if not safe(name):raise ValueError('Опасный путь файла')
        path=folder/name
        limit=(32 if kind=='app' else 512)*1024*1024
        if not path.is_file() or not 0<path.stat().st_size<=limit:raise ValueError('Нет файла или превышен размер: '+name)
        if path.suffix.lower() not in ('.dapp','.wasm','.iso','.txt','.json','.png','.jpg','.jpeg','.wav','.ogg','.bmp','.tpl'):
            raise ValueError('Не поддерживается тип файла: '+name)
        if kind=='app' and path.suffix.lower()=='.iso':raise ValueError('ISO публикуется отдельным пакетом')
        if path.suffix.lower() in ('.dapp','.txt','.json'):
            text=path.read_bytes()[:1024*1024].decode('utf-8',errors='replace').lower()
            # Только сигналы для человека; общий смысл и изображения оценивает владелец.
            for word in ('политическ','выборы','экстремизм','porn','порн','terrorist','наркотик'):
                if word in text:flags.append(name+': '+word)
    actual={str(p.relative_to(folder)).replace('\\','/') for p in folder.rglob('*') if p.is_file()}
    if actual!=set(files)|{'manifest.json'}:raise ValueError('ZIP содержит файлы вне списка manifest.json')
    return m,flags

def field(body,name):
    match=re.search(r'^### '+re.escape(name)+r'\s*\n+([^\n]+)',body,re.M)
    if not match:raise ValueError('Не заполнено поле '+name)
    return match[1].strip()
def main():
    issue=api(f'repos/{REPO}/issues/{ISSUE}')
    body=issue.get('body') or '';body_sha=hashlib.sha256(body.encode()).hexdigest()
    event=json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text())
    approved=event.get('action')=='labeled' and event.get('label',{}).get('name')=='approved'
    if approved and os.environ['ACTOR'].lower()!=os.environ['OWNER'].lower():
        label('approved',False);comment('Одобрить публикацию может только владелец магазина.');return
    if not approved:
        for name in ('approved','scan-passed','scan-failed'):
            if name in [x['name'] for x in issue['labels']]:label(name,False)
    try:
        url=field(body,'Ссылка на ZIP');sha=field(body,'SHA-256 архива').lower()
        if not re.fullmatch('[a-f0-9]{64}',sha):raise ValueError('Неверный SHA-256')
        with tempfile.TemporaryDirectory() as temp:
            temp=Path(temp);archive=temp/'package.zip';folder=temp/'package';folder.mkdir()
            if download(url,archive)!=sha:raise ValueError('SHA-256 ZIP не совпадает')
            manifest,flags=unpack(archive,folder)
            scan=subprocess.run(['clamscan','--recursive','--infected','--max-filesize=512M','--max-scansize=1024M',str(folder)],capture_output=True,text=True)
            if scan.returncode!=0:raise ValueError('ClamAV обнаружил угрозу или не смог завершить проверку')
            latest=api(f'repos/{REPO}/issues/{ISSUE}')
            if hashlib.sha256((latest.get('body') or '').encode()).hexdigest()!=body_sha:raise ValueError('Заявка изменилась во время проверки; отправьте её заново')
            label('scan-passed');label('needs-review')
            if not approved:
                comment('✅ Структура ZIP, SHA-256 и ClamAV: проверка пройдена. Нужна ручная проверка владельцем содержимого и прав.\n\n'+('Контентные флаги: '+', '.join(flags[:15]) if flags else 'Контентные ключевые слова не обнаружены; это не заменяет ручную проверку.'))
                return
            if 'approved' not in [x['name'] for x in latest['labels']]:raise ValueError('Одобрение отозвано')
            tag=manifest['id']+'-'+manifest['version']
            catalog=json.loads(Path('catalog.json').read_text())
            if any(x['id']==manifest['id'] and x['version']==manifest['version'] for x in catalog['items']):raise ValueError('Эта версия уже опубликована')
            # Загрузка релизных assets не исполняет содержимое пакета.
            gh('release','create',tag,'--repo',REPO,'--title',manifest['title']+' '+manifest['version'],'--notes','Проверенный пакет из заявки #'+ISSUE,'--draft')
            assets=[];metadata=[]
            for index,name in enumerate(manifest['files']):
                path=folder/name;asset=f'{index:02d}-'+Path(name).name
                assets.append(str(path)+'#'+asset)
                metadata.append(dict(name=name,url=f'https://github.com/{REPO}/releases/download/{tag}/{asset}',size=path.stat().st_size,sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
            # gh upload использует исходное имя файла; переименовываем копии явно.
            upload=temp/'assets';upload.mkdir();paths=[]
            for index,name in enumerate(manifest['files']):
                import shutil
                dest=upload/f'{index:02d}-{Path(name).name}';shutil.copyfile(folder/name,dest);paths.append(str(dest))
            gh('release','upload',tag,*paths,'--repo',REPO)
            gh('release','edit',tag,'--draft=false','--repo',REPO)
            entry={k:v for k,v in manifest.items() if k in ('id','title','version','description_ru','license','type','entry')};entry['files']=metadata
            catalog['items']=[x for x in catalog['items'] if x['id']!=entry['id']]+[entry]
            current=api(f'repos/{REPO}/contents/catalog.json')
            import base64
            payload=dict(message='Каталог: '+entry['id']+' '+entry['version'],sha=current['sha'],content=base64.b64encode((json.dumps(catalog,ensure_ascii=False,indent=2)+'\n').encode()).decode(),branch='main')
            gh('api',f'repos/{REPO}/contents/catalog.json','--method','PUT','--input','-',input=json.dumps(payload))
            label('published');comment('✅ Опубликовано: https://github.com/'+REPO+'/releases/tag/'+tag)
    except Exception as error:
        label('scan-failed');label('approved',False)
        comment('❌ Пакет не опубликован: '+str(error)[:1500])
        raise
if __name__=='__main__':main()
