"""Original offline daily Bridges (Hashi). The Pi owns a single session."""
from datetime import date, datetime, timedelta
from functools import lru_cache
import json
from pathlib import Path
import secrets
from zoneinfo import ZoneInfo

SIZE = 7
START = date(2027, 1, 4)  # Monday; catalogue follows weekdays.
LOCAL = ZoneInfo('Europe/Bratislava')
MAX_MOVES = 4096
MAX_RECORDS = 730


def today():
    return datetime.now(LOCAL).date()


def edges_for(nodes):
    """Only the nearest island horizontally and vertically is reachable."""
    nodes = set(nodes)
    edges = []
    for i in sorted(nodes):
        r, c = divmod(i, SIZE)
        east = next((r * SIZE + x for x in range(c + 1, SIZE) if r*SIZE+x in nodes), None)
        south = next((x * SIZE + c for x in range(r + 1, SIZE) if x*SIZE+c in nodes), None)
        if east is not None:
            edges.append((i, east))
        if south is not None:
            edges.append((i, south))
    return tuple(edges)


def crossing(e, f):
    """Shared endpoints are legal; strict interior intersections are not."""
    a,b = e; c,d = f
    ar,ac = divmod(a,SIZE); br,bc = divmod(b,SIZE)
    cr,cc = divmod(c,SIZE); dr,dc = divmod(d,SIZE)
    if ar == br and cc == dc:
        return ac < cc < bc and cr < ar < dr
    if cr == dr and ac == bc:
        return cc < ac < dc and ar < cr < br
    return False


def connected(nodes, edges, values):
    if not nodes:
        return False
    neighbours = {n: [] for n in nodes}
    for (a,b), v in zip(edges,values):
        if v:
            neighbours[a].append(b); neighbours[b].append(a)
    first = next(iter(neighbours)); seen = {first}; stack = [first]
    while stack:
        for n in neighbours[stack.pop()]:
            if n not in seen:
                seen.add(n); stack.append(n)
    return len(seen) == len(nodes)


@lru_cache(maxsize=1)
def catalog():
    raw=json.loads((Path(__file__).parent.parent/'assets'/'hashi.json').read_text())
    return tuple(tuple((int(i),int(n)) for i,n in puzzle) for puzzle in raw)


def daily(day):
    return catalog()[(day-START).days % len(catalog())]


class Session:
    def __init__(self, clock=today):
        self.clock=clock; self.path=None; self.day=None
        self.rev=secrets.randbelow(1<<30)
        self.records={}; self.history=[]; self.selected=None
        self.storage_error=False; self.message=''

    def ensure_today(self):
        day=self.clock()
        if day != self.day:
            self.day=day; self.nodes=dict(daily(day)); self.edges=edges_for(self.nodes)
            self.cross=tuple(tuple(j for j,f in enumerate(self.edges) if crossing(e,f)) for e in self.edges)
            self.reset(); self.save()

    def reset(self):
        self.values=[0]*len(self.edges)
        self.history=[]; self.selected=None
        self.message='Ťukni na dva susedné ostrovy.'

    def degrees(self):
        result=dict.fromkeys(self.nodes,0)
        for (a,b),v in zip(self.edges,self.values):
            result[a]+=v; result[b]+=v
        return result

    @property
    def done(self):
        return self.degrees()==self.nodes and connected(self.nodes,self.edges,self.values)

    def set_edge(self,index,value):
        old=self.values[index]
        if self.done or len(self.history)>=MAX_MOVES or value not in (0,1,2) or value==old:
            return False
        a,b=self.edges[index]; deg=self.degrees()
        if value>old:
            if any(self.values[j] for j in self.cross[index]):
                self.message='Mosty sa nesmú krížiť.'; return False
            if deg[a]+value-old>self.nodes[a] or deg[b]+value-old>self.nodes[b]:
                self.message='Počet mostov na ostrove je plný.'; return False
        self.values[index]=value
        self.history.append((index,old,value))
        return True

    def save(self):
        if self.path is None or self.day is None:
            return
        from ..config import write_private
        payload={'date':self.day.isoformat(),'moves':[[i,new] for i,_,new in self.history], 'records':self.records}
        try:
            write_private(self.path,json.dumps(payload,separators=(',',':')).encode());self.storage_error=False
        except OSError:
            self.storage_error=True

    def attach(self,path):
        self.path=Path(path);old=self.path;self.path=None
        try:self.ensure_today()
        finally:self.path=old
        try:
            # Bound persisted data as well as requests.
            if self.path.stat().st_size>100_000:
                raise ValueError('oversize')
            data=json.loads(self.path.read_text())
            records=data.get('records',{})
            if isinstance(records,dict):
                self.records={k:v for k,v in sorted(records.items())[-MAX_RECORDS:] if self.valid_record(k,v)}
            moves=data.get('moves',[])
            if data.get('date')==self.day.isoformat() and isinstance(moves,list) and len(moves)<=MAX_MOVES:
                self.reset()
                for move in moves:
                    if (not isinstance(move,list) or len(move)!=2 or type(move[0]) is not int or
                        type(move[1]) is not int or not 0<=move[0]<len(self.edges) or not self.set_edge(*move)):
                        self.reset();break
                else:self.message='Vyriešené!' if self.done else 'Pokračuj v úlohe.'
        except (OSError,ValueError,TypeError,AttributeError):
            pass
        self.save()

    @staticmethod
    def valid_record(key,value):
        try:
            day=date.fromisoformat(key)
            return day.isoformat()==key and type(value) is int and len(daily(day))-1<=value<=MAX_MOVES
        except (ValueError,TypeError):return False

    def command(self,kind,value=None):
        self.ensure_today()
        if kind=='reset':
            self.reset()
        elif kind=='undo':
            if self.history:
                i,old,_=self.history.pop(); self.values[i]=old
                self.selected=None; self.message='Ťah vrátený.'
        elif kind=='island' and not self.done and type(value) is int and value in self.nodes:
            if self.selected is None:
                self.selected=value; self.message='Vyber susedný ostrov.'
            elif self.selected==value:
                self.selected=None; self.message='Ťukni na dva susedné ostrovy.'
            else:
                e=tuple(sorted((self.selected,value)))
                if e in self.edges:
                    i=self.edges.index(e);old=self.values[i]
                    # Cycle 0→1→2→0, omitting impossible 2nd bridge. This
                    # permits removal even at a degree-1 island or full node.
                    a,b=e;deg=self.degrees();new=(old+1)%3
                    if old==1 and (deg[a]>=self.nodes[a] or deg[b]>=self.nodes[b]):
                        new=0
                    if self.set_edge(i,new):
                        self.message='Vytvor jeden súvislý ostrovný svet.'
                        self.selected=None
                    else:
                        # Keep first island highlighted so retry is easy.
                        if len(self.history)>=MAX_MOVES:self.message='Limit ťahov. Skús znova.'
                else:
                    self.selected=value; self.message='Ostrovy musia byť priami susedia.'
        if self.done:
            key=self.day.isoformat()
            self.records[key]=min(self.records.get(key,MAX_MOVES),len(self.history))
            self.records=dict(sorted(self.records.items())[-MAX_RECORDS:])
            self.selected=None; self.message='Vyriešené! Všetky ostrovy sú spojené.'
        elif self.degrees()==self.nodes:
            self.message='Počty sedia, ale ostrovy nie sú prepojené.'
        self.rev+=1;self.save()

    def snapshot(self):
        self.ensure_today(); key=self.day.isoformat(); deg=self.degrees()
        prev=self.day if key in self.records else self.day-timedelta(days=1)
        streak=0
        while prev.isoformat() in self.records:
            streak+=1;prev-=timedelta(days=1)
        return dict(id=key, revision=self.rev, size=SIZE,
                    islands=[dict(cell=i, target=n, current=deg[i]) for i,n in sorted(self.nodes.items())],
                    bridges=[dict(a=a,b=b,count=v) for (a,b),v in zip(self.edges,self.values) if v],
                    selected=self.selected, moves=len(self.history), placed=sum(deg[i]==n for i,n in self.nodes.items()),
                    total=len(self.nodes), bridge_count=sum(self.values), best=self.records.get(key), streak=streak,
                    solved=len(self.records), done=self.done, undo=bool(self.history),
                    difficulty='Ľahká' if self.day.weekday()<2 else 'Stredná' if self.day.weekday()<4 else 'Ťažká',
                    message=self.message,storage_error=self.storage_error)
