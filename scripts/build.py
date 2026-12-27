import zipfile,re,json,sys,os,datetime,subprocess,tempfile,urllib.request,concurrent.futures as cf,xml.etree.ElementTree as ET
YEAR=2027
PAGE_DIR='me-52bc3ae0'  # personal page lives here; the site root points to the group page
AREAS=['尼曼區','古城區','濱河區','北門區','其他']
CATS=['咖啡甜點','餐廳','雜貨','其他']
NS='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
RN='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
HERE=os.path.dirname(os.path.abspath(__file__))
CACHE=os.path.join(HERE,'coords.json')
def sheet_id():  # kept out of git: anyone with the id can open the sheet, private rows included
    return open(os.path.join(HERE,'sheet_id.txt')).read().strip()

def load(path):
    z=zipfile.ZipFile(path)
    ss=[''.join(t.text or '' for t in si.iter(NS+'t')) for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall(NS+'si')]
    sh=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
    rels={r.get('Id'):r.get('Target') for r in ET.fromstring(z.read('xl/worksheets/_rels/sheet1.xml.rels'))}
    links={h.get('ref'):rels.get(h.get(RN+'id')) for h in sh.iter(NS+'hyperlink') if h.get(RN+'id')}
    cells={}
    for c in sh.iter(NS+'c'):
        v=c.find(NS+'v');t=c.get('t')
        if t=='inlineStr':val=''.join(x.text or '' for x in c.iter(NS+'t'))
        elif v is None:continue
        elif t=='s':val=ss[int(v.text)]
        else:val=v.text
        cells[c.get('r')]=(val,t)
    return cells,links

FILLS={'FFF3F3F3':'skip','FF00FFFF':'alt'}  # very light gray = others' plan (folded), cyan = the replacement
def marks(path):  # {row number: mark} from the background color of column C
    z=zipfile.ZipFile(path);st=ET.fromstring(z.read('xl/styles.xml'))
    fills=[]
    for f in st.find(NS+'fills'):
        p=f.find(NS+'patternFill');c=None if p is None else p.find(NS+'fgColor')
        fills.append(c.get('rgb') if c is not None and p.get('patternType') not in (None,'none') else None)
    xf=[int(x.get('fillId',0)) for x in st.find(NS+'cellXfs')]
    out={}
    for c in ET.fromstring(z.read('xl/worksheets/sheet1.xml')).iter(NS+'c'):
        m=re.fullmatch(r'C(\d+)',c.get('r'));k=m and FILLS.get(fills[xf[int(c.get('s',0))]])
        if k:out[int(m[1])]=k
    return out

def resolve(u):
    try:
        f=subprocess.run(['curl','-sL','-o','/dev/null','-w','%{url_effective}','--max-time','25',u],capture_output=True,text=True).stdout
    except Exception:return None
    m=re.search(r'!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)',f) or re.search(r'@(-?\d+\.\d+),(-?\d+\.\d+)',f)
    return [float(m.group(1)),float(m.group(2))] if m else None

def coords(urls):
    try:cache=json.load(open(CACHE))
    except Exception:cache={}
    todo=sorted({u for u in urls if u and 'maps.app.goo.gl' in u and not cache.get(u)})
    if todo:
        with cf.ThreadPoolExecutor(8) as ex:
            for u,v in zip(todo,ex.map(resolve,todo)):
                if v:cache[u]=v
                else:print('WARN 座標解析失敗',u)
        json.dump(cache,open(CACHE,'w'),ensure_ascii=False,indent=0)
    return cache

def area_of(lat,lng):
    if 18.790<=lat<=18.808 and 98.960<=lng<=98.980:return '尼曼區'
    if 98.980<lng<=98.9985 and 18.7765<=lat<=18.7965:return '古城區'
    if 98.9985<lng<=99.017 and 18.770<=lat<=18.800:return '濱河區'
    if 18.7965<lat<=18.810 and 98.980<lng<=98.995:return '北門區'
    return '其他'

OVR={'Nam Ngiao yong @Tanin Market':'餐廳','mr.pierre money exchange':'其他'}
AREA_OVR={'週日夜市':'古城區'}
def cat_of(name,note):
    if name in OVR:return OVR[name]
    t=name+' '+note
    if re.search(r'massage|spa\b|按摩|寺|^Wat |藝術村',t,re.I):return '其他'
    if '麵' in note and '麵包' not in note:return '餐廳'
    if re.search(r'Market|市集|市場|夜市',t,re.I):return '其他'
    if re.search(r'選物|居家|線香|雜貨|Lifestyle|Objects|Store',t,re.I) and not re.search(r'Dirty|咖啡',t):return '雜貨'
    if re.search(r'Dirty|拉花|Matcha|泰奶|咖啡|coffee|cafe|roaster|brew|糕點|冰淇淋|優格|Berry|DESSERT|bakery|麵包|sourdough|TEA',t,re.I):return '咖啡甜點'
    if re.search(r'餐廳|烤雞|咖哩|麵|飯|船麵|煎餅|陶鍋|打拋|拉麵|Kitchen|Cooking|Roasted|Noodle|Cuisine|Khao|Roti|Home16|Samcook|Bacon|Kiow',t,re.I):return '餐廳'
    return '其他'

FIXED_NAME=re.compile(r'機場|入住|宿泊|CHECK ?OUT|前往|一日|^Airbnb')
def is_stay(n):return bool(re.match(r'(入住|宿泊)[：:]',n) or n.startswith('Airbnb'))
def norm(n):return re.sub(r'[\s\W_]+','',re.sub(r'^(早餐|午餐|晚餐)[：:]','',n)).lower()

def build(path):
    cells,links=load(path)
    rows=max(int(re.sub(r'\D','',k)) for k in cells)
    def g(col,r):return cells.get(f'{col}{r}',('',None))
    def s(col,r):return (g(col,r)[0] or '').strip()
    # columns are found by their row-1 title, so inserting a column does not shift them
    head={s(c,1).upper():c for c in 'ABCDEFGHIJ' if s(c,1)}
    OFF=head.get('公休');HOURS=head['營業時間'];PAY=[head[k] for k in ('THB','NTD') if k in head]
    def nomoney(t):  # amounts are never published: keep only the wording before an amount
        if not re.search(r'[$＄฿]',t):return t
        parts=[re.split(r'(?:加小費)?(?:NT)?\s*[$＄฿]',x)[0].strip() for x in re.split(r'[，,]',t)]
        return '，'.join(x for x in parts if x)
    def tm(r):
        v,t=g('B',r)
        if not v:return ''
        try:
            f=float(v)
            if f<1:m=round(f*1440);return f'{m//60:02d}:{m%60:02d}'
        except:pass
        v=v.strip()
        return v if re.fullmatch(r'\d{1,2}:\d\d',v) else ''
    days=[];secs=[];extras=[];cur=None;kind=None;extra=False;lab='';nurl=0
    warn=[];mark=marks(path)
    for r in range(2,rows+1):
        a=re.sub(r'\s+','',s('A',r));name=s('C',r)
        m=re.match(r'(\d+)/(\d+)（(.)）',a)
        if m:
            mo,dd,wd=m.groups()
            if days and int(mo)>int(days[-1]['key'][:2])+1:
                warn.append(f'第{r}列日期「{a}」月份疑似打錯，已當作 {days[-1]["key"][:2]} 月');mo=days[-1]['key'][:2]
            key=f'{int(mo):02d}/{int(dd):02d}'
            cur={'date':f'{key}（{wd}）','key':key,'wd':wd,'areas':[],'items':[]};days.append(cur);kind='day';extra=False
        elif a and a!='日期':
            cur={'title':a,'items':[]};secs.append(cur);kind='sec'
        b=s('B',r)
        if b and not tm(r):lab=b
        if not name:
            if any(s(c,r) for c in PAY) and not any(s(c,r) for c in ('A','B','C','D',HOURS)):
                if kind=='day':extra=True  # amount-only total row ends the day blocks
            continue
        if cur is None:continue
        an=[x+'區' for x in re.findall(r'尼曼|古城|濱河|北門',name)]  # 「區」 may be omitted
        if kind=='day' and not extra and an and not re.sub(r'地區|(?:尼曼|古城|濱河|北門)區?|[：:＋+、/／\s]','',name):
            cur['areas']+=[x for x in an if x not in cur['areas']];continue
        url=links.get(f'C{r}') or ''
        if name.startswith('http'):
            nurl+=1;url=name;name=(lab or '連結')+(f' {nurl}' if nurl>1 else '')
        note=nomoney(s('D',r));off=s(OFF,r) if OFF else ''
        it=dict(time=tm(r),name=name,note=note,hours=s(HOURS,r),thb='',ntd='',url=url,noteUrl=links.get(f'D{r}') or '')
        def add_off(x):  # only closure wording is shown (not 無 / 天天開 / 待確認)
            if re.search('休|僅',off) and '待確認' not in off and off not in x['note']:
                x['note']=f"{x['note']}／{off}" if x['note'] else off
        if kind=='day' and extra:add_off(it);extras.append((None,it))
        elif kind=='day':
            n=it['name'];it['k']='shop';it['tag']=''
            if is_stay(n):it['k']='stay'
            elif '機場' in n:it['k']='move';it['tag']='航班'
            elif re.match(r'CHECK ?OUT',n):it['k']='move';it['tag']='退房'
            elif n.startswith('前往'):it['k']='move';it['tag']='交通'
            elif '一日' in n:it['k']='plan';it['tag']='一日遊'
            if '訂位' in it['note']:
                it['k']='book';it['tag']='已訂位'
                bk=re.sub(r'[＋+]*已?訂位[：:]?','',it['note']).strip()
                it['note']=f'訂位：{bk}' if bk else ''
            if it['k']=='shop':it['cat']=cat_of(re.sub(r'^(早餐|午餐|晚餐)[：:]\s*','',n).strip(),it['note'])
            if r in mark:it[mark[r]]=True
            add_off(it);cur['items'].append(it)
        else:
            add_off(it)
            extras.append((cur['title'],it))
    cc=coords([it['url'] for _,it in extras])
    byarea={a:[] for a in AREAS};seen={}
    for ar,it in extras:
        it['name']=re.sub(r'^(早餐|午餐|晚餐)[：:]\s*','',it['name']).strip()
        k=norm(it['name'])
        if k in seen:
            o=seen[k]
            for f in ('note','hours','url','noteUrl'):
                if len(it[f])>len(o[f]):o[f]=it[f]
            continue
        if not ar:
            c=cc.get(it['url']);ar=AREA_OVR.get(it['name']) or (area_of(*c) if c else '其他')
            if not c and it['name'] not in AREA_OVR and 'maps.app' in it['url']:warn.append(f'{it["name"]} 沒有座標，歸入「其他」')
        it['k']='shop';it['tag']='';it['cat']=cat_of(it['name'],it['note'])
        seen[k]=it;byarea.setdefault(ar,[]).append(it)
    order=[a for a in AREAS if byarea[a]]+[a for a in byarea if a not in AREAS and byarea[a]]
    for a in order:byarea[a].sort(key=lambda x:CATS.index(x['cat']))
    return dict(name='清邁漫遊',days=days,refs=[dict(title=a,items=byarea[a]) for a in order]),warn

def main():
    root=os.path.dirname(HERE)
    tmp=os.path.join(tempfile.mkdtemp(),'s.xlsx')
    urllib.request.urlretrieve(f'https://docs.google.com/spreadsheets/d/{sheet_id()}/export?format=xlsx',tmp)
    d,warn=build(tmp)
    for w in warn:print('WARN',w)
    if len(d['days'])<1 or sum(len(x['items']) for x in d['days'])<10:sys.exit('parsed data looks wrong, aborting')
    p=os.path.join(root,PAGE_DIR,'index.html');h=open(p,encoding='utf-8').read()
    new,n=re.subn(r'var D=.*?;\nvar tabs',lambda m:'var D='+json.dumps(d,ensure_ascii=False,separators=(',',':'))+';\nvar tabs',h,count=1,flags=re.S)
    if n!=1:sys.exit('index.html marker not found')
    if new!=h:open(p,'w',encoding='utf-8').write(new);print('updated')
    else:print('no change')
    import group;group.write(tmp)
if __name__=='__main__':main()
