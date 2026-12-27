# Group page for travel companions, built from the 「團體版」 tab into group/index.html.
# Blue rows are suggestions for the block above them: a row named …自由行 or …附近.
import csv,datetime,io,json,os,re,zipfile,xml.etree.ElementTree as ET
import build

TAB='團體版'
BLUE='FF00FFFF'

def sheet_path(z,name):
    wb=ET.fromstring(z.read('xl/workbook.xml'))
    rels={r.get('Id'):r.get('Target') for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
    for s in wb.iter(build.NS+'sheet'):
        if s.get('name')==name:return 'xl/'+rels[s.get(build.RN+'id')]
    raise SystemExit(f'找不到「{name}」分頁')

def nomoney(t):  # amounts are never published
    if not re.search(r'[$＄฿]',t):return t
    parts=[re.split(r'(?:加小費)?(?:NT)?\s*[$＄฿]',x)[0].strip() for x in re.split(r'[，,]',t)]
    return '，'.join(x for x in parts if x)

def kind_of(name,note):
    if re.search(r'藤編|陶器|陶瓷',note):return '雜貨'
    return build.cat_of(name,note)

def parse(path):
    z=zipfile.ZipFile(path);sp=sheet_path(z,TAB);sh=ET.fromstring(z.read(sp))
    ss=[''.join(t.text or '' for t in si.iter(build.NS+'t')) for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall(build.NS+'si')]
    rp=sp.replace('worksheets/','worksheets/_rels/')+'.rels'
    rels={r.get('Id'):r.get('Target') for r in ET.fromstring(z.read(rp))} if rp in z.namelist() else {}
    links={h.get('ref'):rels.get(h.get(build.RN+'id')) for h in sh.iter(build.NS+'hyperlink') if h.get(build.RN+'id')}
    st=ET.fromstring(z.read('xl/styles.xml'));fills=[]
    for f in st.find(build.NS+'fills'):
        p=f.find(build.NS+'patternFill');c=None if p is None else p.find(build.NS+'fgColor')
        fills.append(c.get('rgb') if c is not None and p.get('patternType') not in (None,'none') else None)
    xf=[int(x.get('fillId',0)) for x in st.find(build.NS+'cellXfs')]
    cells={};blue=set()
    for c in sh.iter(build.NS+'c'):
        col,row=re.fullmatch(r'([A-Z]+)(\d+)',c.get('r')).groups()
        if col=='C' and fills[xf[int(c.get('s',0))]]==BLUE:blue.add(int(row))
        v=c.find(build.NS+'v');t=c.get('t')
        if t=='inlineStr':val=''.join(x.text or '' for x in c.iter(build.NS+'t'))
        elif v is None:continue
        elif t=='s':val=ss[int(v.text)]
        else:val=v.text
        cells[(col,int(row))]=val.strip()
    s=lambda c,r:cells.get((c,r),'')
    head={s(c,1):c for c in 'ABCDEFGHIJ' if s(c,1)}
    def tm(r):
        v=s(head['時間'],r)
        try:
            f=float(v)
            if f<1:m=round(f*1440);return f'{m//60:02d}:{m%60:02d}'
        except ValueError:pass
        return v if re.fullmatch(r'\d{1,2}:\d\d',v) else ''
    days=[];cur=None;free=None
    for r in range(2,max(k[1] for k in cells)+1):
        m=re.match(r'(\d+)/(\d+)（(.)）',re.sub(r'\s+','',s('A',r)))
        name=s(head['行程'],r)
        if m:cur={'key':f'{int(m[1]):02d}/{int(m[2]):02d}','wd':m[3],'items':[]};days.append(cur);free=None
        if not name:continue
        if cur is None:cur={'key':'','wd':'','items':[]};days.append(cur)
        note=nomoney(s(head['說明'],r));off=s(head['公休'],r) if '公休' in head else ''
        it=dict(time=tm(r),name=name,note=note,hours=s(head['營業時間'],r),
                off=off if re.search('休|僅',off) and '待確認' not in off else '',url=links.get(f'C{r}') or '')
        if name.endswith(('自由行','附近')):  # 「…附近」 is a sub-heading that groups the same way
            it.update(k='free',picks=[],name=name.replace('平河區','濱河區'));free=it;cur['items'].append(it);continue
        if r in blue and free is not None:
            it['cat']=kind_of(name,note);free['picks'].append(it);continue
        free=None
        it['k']='stay' if build.is_stay(name) else 'move' if re.search(r'機場|^CHECK ?OUT|^前往|退房',name) else 'stop'
        if '訂位' in note:
            it['book']=True;who=re.sub(r'[＋+]*已?訂位[：:]?','',note).strip();it['note']=f'訂位：{who}' if who else ''
        cur['items'].append(it)
    # an undated first day is the day before the first dated one
    if days and not days[0]['key'] and len(days)>1:
        mo,d=map(int,days[1]['key'].split('/'))
        prev=datetime.date(build.YEAR,mo,d)-datetime.timedelta(days=1)
        days[0].update(key=f'{prev:%m/%d}',wd='一二三四五六日'[prev.weekday()])
    return {'days':days}

def write(path):
    d=parse(path)
    if sum(len(x['items']) for x in d['days'])<10:raise SystemExit('團體版 parsed data looks wrong, aborting')
    p=os.path.join(os.path.dirname(build.HERE),'group','index.html');h=open(p,encoding='utf-8').read()
    new,n=re.subn(r'var G=.*?;\n',lambda m:'var G='+json.dumps(d,ensure_ascii=False,separators=(',',':'))+';\n',h,count=1)
    if n!=1:raise SystemExit('group/index.html marker not found')
    if new!=h:open(p,'w',encoding='utf-8').write(new);print('group updated')
    else:print('group no change')
    return d
