"""手环预警：只读小米运动健康的本地数据库，和自己过去 30 天比，偏高就提醒。需要 root。
不是医疗诊断工具。配置见同目录 config.json（可选，参考 config.example.json）。
用法：report 看现状 | check 检查并提醒（后台用）| replay 用历史数据演练 | test 发一条测试通知"""
import sqlite3,json,sys,os,time,subprocess,glob,fcntl,statistics as st
from datetime import datetime,timezone,timedelta
PKG='com.mi.health'
STATE='/data/adb/health-watch.json'; LOG='/data/adb/health-watch.log'
LOCK='/data/adb/health-watch.lock'; MARK='/data/adb/health-watch.refreeze'
C={'utc_offset':8,               # 时区，北京时间 = 8
   'hours':['0700','2230'],      # 只在这段时间检查和提醒
   'night_yellow':[7,5],         # 夜里：平均心率、最低心率比平时高多少（两个都要超）
   'night_red':[10,8],
   'day_yellow':12,'day_red':18, # 白天：静坐心率比平时高多少
   'day_blocks':4,               # 白天要连续几个有效半小时
   'frozen_sync_minutes':120,    # App 被停用时，最多多久临时启用一次
   'alarm':True,'calendar_id':1} # 红色级别是否建小米日历闹钟
try: C.update(json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'config.json'))))
except FileNotFoundError: pass
OFF=int(C['utc_offset']*3600); CN=timezone(timedelta(seconds=OFF)); DAY=86400
NIGHT_Y,NIGHT_R=C['night_yellow'],C['night_red']; DAY_Y,DAY_R,DAY_N=C['day_yellow'],C['day_red'],C['day_blocks']
def find_db():   # .../databases/<小米账号>/<地区>/fitness_data，多个账号取最近在用的
    g=glob.glob(f'/data/data/{PKG}/databases/[0-9]*/*/fitness_data')
    if not g: sys.exit('找不到小米运动健康的数据库：确认已 root、已登录小米账号、手环同步过')
    return max(g,key=lambda f:max(os.path.getmtime(x) for x in (f,f+'-wal') if os.path.exists(x)))
DB=find_db(); ACCOUNT=DB.split('/')[-3]
F=lambda t,f='%m-%d %H:%M':datetime.fromtimestamp(t,CN).strftime(f)
dayno=lambda t:(t+OFF)//DAY

def load(since):
    c=sqlite3.connect(f'file:{DB}?mode=ro',uri=True,timeout=10)
    nights=[];asleep=set();steps={};hr={};last=0
    for v, in c.execute("select value from sleep_segment where isDeleted=0 and endTime>?",(since,)):
        j=json.loads(v);a,b=j['bedtime'],j['wake_up_time']
        asleep.update(range(a//1800,b//1800+1))
        if j.get('avg_hr') and j.get('min_hr') and j.get('duration',0)>=180:
            nights.append((b,j['avg_hr'],j['min_hr'],j.get('awake_count') or 0))
    for t,v in c.execute("select time,value from step_record where isDeleted=0 and time>?",(since,)):
        steps[t//1800]=steps.get(t//1800,0)+(json.loads(v).get('steps') or 0)
    for t,v in c.execute("select time,value from hr_record where key='heart_rate' and isDeleted=0 and time>?",(since,)):
        hr.setdefault(t//1800,[]).append(json.loads(v)['bpm']);last=max(last,t)
    c.close()
    days={}
    for b,x in hr.items():
        if len(x)>=2 and b not in asleep and steps.get(b,0)<150 and steps.get(b-1,0)<150:
            days.setdefault(dayno(b*1800),[]).append((b,st.median(x)))
    return sorted(nights),{d:sorted(v) for d,v in days.items()},last

def night_eval(nights,i):
    t,a,m,w=nights[i]
    h=[n for n in nights[:i] if t-30*DAY<n[0]<t-DAY//2]
    if len(h)<10: return None
    ba,bm=st.median(n[1] for n in h),st.median(n[2] for n in h)
    lv=2 if a-ba>=NIGHT_R[0] and m-bm>=NIGHT_R[1] else 1 if a-ba>=NIGHT_Y[0] and m-bm>=NIGHT_Y[1] else 0
    return dict(t=t,avg=a,base=round(ba),min=m,awake=w,level=lv)

def day_eval(days,d,now,after=0):
    h=[st.median(x for _,x in days[e]) for e in range(d-30,d) if len(days.get(e,()))>=4]
    v=[(b,x) for b,x in days.get(d,()) if (b+1)*1800<=now and b*1800>=after]
    if len(h)<10 or not v: return None
    base=st.median(h);lv=0;at=None;hi=None;run={DAY_Y:0,DAY_R:0}
    for i,(b,x) in enumerate(v):
        for k,l in ((DAY_Y,1),(DAY_R,2)):
            run[k]=run[k]+1 if x>=base+k else 0
            if run[k]>=DAY_N and l>lv: lv,at,hi=l,(b+1)*1800,round(st.median(y for _,y in v[i-DAY_N+1:i+1]))
    return dict(t=at or (v[-1][0]+1)*1800,avg=round(st.median(x for _,x in v)),base=round(base),hi=hi,level=lv)

def step(state,nights,days,now):
    """返回要发的提醒 [(级别,标题,正文)]，同一次不舒服只在变重时再提醒，恢复后重新待命"""
    out=[];ep=state.get('level',0)
    if ep and now-state.get('fire',0)>DAY*3//2: ep=0   # 一天半没再偏高，自动过期
    done=[i for i,n in enumerate(nights) if n[0]<=now]
    if done:
        n=night_eval(nights,done[-1])
        if n and now-n['t']<DAY and n['t']>state.get('night',0):
            state['night']=n['t']
            if n['level']: state['fire']=n['t']
            if n['level']>ep:
                out.append((n['level'],'睡眠心率偏高',f"昨晚平均 {n['avg']}，平时 {n['base']}，夜里醒 {n['awake']} 次。可能是身体不舒服的早期信号，先量个体温"));ep=n['level']
            elif n['level']==0 and ep:
                out.append((0,'心率恢复了',f"昨晚睡眠平均心率 {n['avg']}，平时 {n['base']}"));ep=0
    d=day_eval(days,dayno(now),now,state.get('night',0))
    if d and d['level']: state['fire']=max(state.get('fire',0),d['t'])
    if d and d['level']>ep:
        out.append((d['level'],'静坐心率偏高',f"到 {F(d['t'],'%H:%M')} 为止坐着时一直约 {d['hi']}，平时 {d['base']}。没喝酒、没熬夜的话，先量个体温"));ep=d['level']
    state['level']=ep
    return out

def run(*a,**kw):
    env={'PATH':'/system/bin:/system/xbin','ANDROID_ROOT':'/system','ANDROID_DATA':'/data'}
    for k in ('BOOTCLASSPATH','DEX2OATBOOTCLASSPATH','SYSTEMSERVERCLASSPATH','ANDROID_ART_ROOT','ANDROID_I18N_ROOT','ANDROID_TZDATA_ROOT'):
        if k in os.environ: env[k]=os.environ[k]
    r=subprocess.run(a,env=env,capture_output=True,text=True,timeout=30,**kw);return r.returncode,(r.stdout+r.stderr).strip()
def log(m):
    with open(LOG,'a') as f: f.write(F(time.time(),'%F %T')+' '+m+'\n')
def notify(title,text,tag='health'):
    r=run('/system/bin/cmd','notification','post','-S','bigtext','-t',title,tag,text,user=2000,group=2000,extra_groups=[])  # root 身份发会被系统丢掉
    log(f'通知 {title} {text} rc={r[0]}');return r
def ring(title):  # 小米日历闹钟，会响铃；标题不能有空格、冒号、逗号
    C='content://com.android.calendar';s=(int(time.time())//60+2)*60
    run('/system/bin/content','insert','--uri',C+'/events','--bind','calendar_id:i:1','--bind','title:s:'+title,'--bind',f'dtstart:l:{s}000','--bind',f'dtend:l:{s+600}000','--bind','eventTimezone:s:Asia/Shanghai','--bind','hasAlarm:i:1')
    o=run('/system/bin/content','query','--uri',C+'/events','--projection','_id','--where',f"dtstart={s}000 AND title='{title}' AND deleted=0")[1]
    if '_id=' not in o: log('建日历失败 '+o[:200]);return
    i=o.split('_id=')[-1].split()[0].strip(',')
    run('/system/bin/content','insert','--uri',C+'/reminders','--bind','event_id:i:'+i,'--bind','minutes:i:0','--bind','method:i:1')
    run('/system/bin/content','insert','--uri',C+'/extendedproperties?caller_is_syncadapter=true&account_name='+ACCOUNT+'&account_type=com.xiaomi','--bind','event_id:i:'+i,'--bind','name:s:agenda_info','--bind','value:s:{"need_alarm"\\:true}')
    log(f'闹钟 id={i} {title}')

def newest():
    c=sqlite3.connect(f'file:{DB}?mode=ro',uri=True,timeout=10)
    t=c.execute("select max(time) from hr_record where key='heart_rate' and time>?",(time.time()-45*DAY,)).fetchone()[0] or 0
    c.close();return t
def thaw():
    """小米运动健康被系统冻结（进程在、但挂起不动）时先解冻，返回解冻了几个"""
    uid=os.stat('/data/data/'+PKG).st_uid;n=0
    g=f'/sys/fs/cgroup/apps/uid_{uid}'
    for f in [g+'/cgroup.freeze']+glob.glob(g+'/pid_*/cgroup.freeze'):
        try:
            if open(f).read().strip()=='1':
                open(f,'w').write('0');n+=1
        except OSError: pass
    for name in (PKG,PKG+':device'): run('/system/bin/am','unfreeze',name)
    return n
def frozen(): return 'package:'+PKG in run('/system/bin/pm','list','packages','-d',PKG)[1].split()
def on_top(): return any(PKG+'/' in l for l in run('/system/bin/dumpsys','activity','activities')[1].splitlines() if 'topResumedActivity' in l)
def refreeze():
    if on_top(): return   # 用户正在看，留着标记，下一轮再冻
    run('/system/bin/pm','disable-user','--user','0',PKG)
    if frozen(): os.path.exists(MARK) and os.remove(MARK)
    else: log('冻回去失败')
def sync_band(max_age=900):
    """后台让小米运动健康从手环拉数据，不弹到前台。App 被冻结工具停用时：临时解冻，同步完冻回去"""
    lock=open(LOCK,'w');fcntl.flock(lock,fcntl.LOCK_EX)
    if os.path.exists(MARK) and not frozen(): refreeze()   # 上次中途被打断，补冻
    t0=newest();age=time.time()-t0
    if age<max_age: return True
    was=frozen()
    if was and age<C['frozen_sync_minutes']*60 and max_age: return True   # 省电
    ok=False
    try:
        if was:
            open(MARK,'w').close();run('/system/bin/pm','enable','--user','0',PKG);time.sleep(2)
        thaw()
        run('/system/bin/am','start-foreground-service','-n',PKG+'/com.xiaomi.fitness.keep_alive.KeepAliveService')
        for _ in range(16 if was else 9):
            thaw();run('/system/bin/am','broadcast','-a','com.mi.health.widget.action.request.sync','-p',PKG)
            time.sleep(8)
            if newest()>t0: ok=True;time.sleep(8);break   # 再等几秒，让睡眠数据也写完
    finally:
        if was: refreeze()
    log(f"同步{'成功' if ok else '没拉到新数据'} {F(t0)} → {F(newest())} 用时 {round(time.time()-t0-age)} 秒{'（临时解冻）' if was else ''}")
    return ok

def main(cmd):
    now=int(time.time())
    if cmd=='test': print(notify('手环预警测试','能看到这条就说明通知正常'));return
    if cmd=='start': log('启动');return
    if cmd=='check':
        if not C['hours'][0]<=F(now,'%H%M')<=C['hours'][1]: return
        sync_band();now=int(time.time())
    if cmd=='report' and time.time()-newest()>900: sync_band(0)   # 用户在问，冻结着也马上拉
    nights,days,last=load(0 if cmd=='replay' else now-45*DAY)
    if cmd=='replay':
        s={};k=0
        for d in range(min(days)+1,dayno(now)+1):
            for h in range(7,23):
                t=d*DAY-OFF+h*3600
                for lv,a,b in step(s,nights,days,t): k+=lv>0;print(F(t,'%Y-%m-%d %H:%M'),['恢复','黄色','红色'][lv],a,b.split('。')[0])
        print('提醒次数',k,'天数',dayno(now)-min(days));return
    try: s=json.load(open(STATE))
    except Exception: s={}
    if cmd=='report':
        print('最新数据',F(last),'| 当前状态',['正常','黄色','红色'][s.get('level',0)])
        for i in range(max(0,len(nights)-7),len(nights)):
            n=night_eval(nights,i)
            if n: print('夜',F(n['t']),'平均',n['avg'],'平时',n['base'],'最低',n['min'],'醒',n['awake'],['','黄','红'][n['level']])
        for d in range(dayno(now)-6,dayno(now)+1):
            e=day_eval(days,d,now)
            if e: print('昼',F(d*DAY-OFF,'%m-%d'),'静坐',e['avg'],'平时',e['base'],['','黄','红'][e['level']])
        return
    today=F(now,'%F')
    for lv,a,b in step(s,nights,days,now):
        notify(['','⚠️ ','🔴 '][lv]+a,b)
        if lv==2 and C['alarm']: ring('手环预警_'+a+'_先量体温')
    if F(now,'%H%M')>='0930' and last<dayno(now)*DAY-OFF+5*3600 and s.get('stale')!=today:
        notify('手环数据没传过来','自动同步没成功，看看手环有没有戴着、有没有电、蓝牙开没开','health-sync');s['stale']=today
    json.dump(s,open(STATE+'.t','w'));os.replace(STATE+'.t',STATE)
main(sys.argv[1] if len(sys.argv)>1 else 'report')
