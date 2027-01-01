"""Small standard-chess ruleset for Lichess daily puzzles, no engine dependency.

The solution is supplied by Lichess; we validate positions/legality and play the
curated opponent responses locally. We don't calculate alternative solutions.
"""
from __future__ import annotations
from dataclasses import dataclass
from functools import lru_cache
import json
import math
import secrets
from pathlib import Path
import re
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError

URL="https://lichess.org/api/puzzle/daily"
SOURCE="https://lichess.org/training/daily"
START="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
FILES="abcdefgh"
PIECES="PNBRQKpnbrqk"
KNIGHT=((1,2),(2,1),(-1,2),(-2,1),(1,-2),(2,-1),(-1,-2),(-2,-1))
DIAG=((1,1),(1,-1),(-1,1),(-1,-1))
ORTH=((1,0),(-1,0),(0,1),(0,-1))


def square(name):
    if not isinstance(name,str) or not re.fullmatch("[a-h][1-8]",name):
        raise ValueError("Invalid square")
    return FILES.index(name[0])+8*(int(name[1])-1)


def notation(i):
    return FILES[i%8]+str(i//8+1)


def step(i,dx,dy):
    x,y=i%8+dx,i//8+dy
    return y*8+x if 0<=x<8 and 0<=y<8 else -1


@dataclass(frozen=True)
class Position:
    board: tuple[str,...]
    white: bool
    castles: str=""
    ep: int=-1


def fen(text):
    if not isinstance(text,str) or len(text)>120:raise ValueError("Invalid FEN")
    fields=text.split()
    if len(fields)!=6 or fields[1] not in ("w","b"):raise ValueError("Invalid FEN fields")
    rows=fields[0].split("/")
    if len(rows)!=8:raise ValueError("Invalid FEN rows")
    result=[]
    for row in reversed(rows):
        out=[]
        for ch in row:
            if ch in PIECES:out.append(ch)
            elif ch in "12345678":out.extend([""]*int(ch))
            else:raise ValueError("Invalid FEN piece")
        if len(out)!=8:raise ValueError("Invalid FEN row")
        result.extend(out)
    if result.count("K")!=1 or result.count("k")!=1:raise ValueError("Invalid kings")
    if any(p.lower()=="p" for p in result[:8]+result[56:]):raise ValueError("Invalid pawn")
    rights=fields[2] if fields[2]!="-" else ""
    if any(r not in "KQkq" for r in rights) or len(set(rights))!=len(rights):raise ValueError("Invalid castling rights")
    ep=square(fields[3]) if fields[3]!="-" else -1
    if ep>=0 and ep//8!=(5 if fields[1]=="w" else 2):raise ValueError("Invalid en passant")
    return Position(tuple(result),fields[1]=="w",rights,ep)


def attacked(pos,target,by_white):
    b=pos.board
    pawn,knight,king=("P","N","K") if by_white else ("p","n","k")
    for dx in (-1,1):
        i=step(target,dx,-1 if by_white else 1)
        if i>=0 and b[i]==pawn:return True
    for dx,dy in KNIGHT:
        i=step(target,dx,dy)
        if i>=0 and b[i]==knight:return True
    for dx,dy in DIAG+ORTH:
        i=step(target,dx,dy);distance=1
        while i>=0:
            p=b[i]
            if p:
                if p.isupper()==by_white and (p.lower()=="q" or p.lower()==("b" if dx and dy else "r") or (distance==1 and p==king)):
                    return True
                break
            i=step(i,dx,dy);distance+=1
    return False


def checked(pos,white):
    return attacked(pos,pos.board.index("K" if white else "k"),not white)


def pseudo(pos):
    b=pos.board;white=pos.white
    for i,p in enumerate(b):
        if not p or p.isupper()!=white:continue
        kind=p.lower()
        def valid(j):
            return j>=0 and (not b[j] or (b[j].isupper()!=white and b[j].lower()!="k"))
        def pawnmove(j):
            return [(i,j,c) for c in "qrbn"] if j//8 in (0,7) else [(i,j,"")]
        if kind=="p":
            dy=1 if white else -1;j=step(i,0,dy)
            if j>=0 and not b[j]:
                yield from pawnmove(j)
                k=step(j,0,dy)
                if i//8==(1 if white else 6) and k>=0 and not b[k]:yield i,k,""
            for dx in (-1,1):
                j=step(i,dx,dy)
                if j>=0 and ((b[j] and valid(j)) or (j==pos.ep and not b[j] and b[j-8*dy]==("p" if white else "P"))):
                    yield from pawnmove(j)
        elif kind=="n" or kind=="k":
            for dx,dy in KNIGHT if kind=="n" else DIAG+ORTH:
                j=step(i,dx,dy)
                if valid(j):yield i,j,""
            if kind=="k" and i==(4 if white else 60) and not checked(pos,white):
                for right,rook,j,empty,through in (
                    (("K" if white else "k"),i+3,i+2,(i+1,i+2),i+1),
                    (("Q" if white else "q"),i-4,i-2,(i-1,i-2,i-3),i-1)):
                    if right in pos.castles and b[rook]==("R" if white else "r") and not any(b[x] for x in empty):
                        # Test the intermediate board *after* king has left its origin.
                        transit=apply_unchecked(pos,(i,through,""))
                        if not checked(transit,white):yield i,j,""
        else:
            dirs=DIAG if kind=="b" else ORTH if kind=="r" else DIAG+ORTH
            for dx,dy in dirs:
                j=step(i,dx,dy)
                while valid(j):
                    yield i,j,""
                    if b[j]:break
                    j=step(j,dx,dy)


def apply_unchecked(pos,move):
    i,j,promotion=move;b=list(pos.board);p=b[i];captured=b[j];b[i]="";b[j]=p
    white=pos.white;kind=p.lower();ep=-1;rights=pos.castles
    if kind=="p":
        if j==pos.ep and not captured and i%8!=j%8:b[j-8*(1 if white else -1)]=""
        if abs(j-i)==16:ep=(i+j)//2
        if promotion:b[j]=promotion.upper() if white else promotion
    if kind=="k":
        rights=rights.replace("K" if white else "k","").replace("Q" if white else "q","")
        if abs(j-i)==2:
            rook=i+3 if j>i else i-4;dest=i+1 if j>i else i-1;b[dest]=b[rook];b[rook]=""
    for origin,right in ((0,"Q"),(7,"K"),(56,"q"),(63,"k")):
        if i==origin or j==origin:rights=rights.replace(right,"")
    return Position(tuple(b),not white,rights,ep)


@lru_cache(maxsize=256)
def legal(pos):
    return tuple(m for m in pseudo(pos) if not checked(apply_unchecked(pos,m),pos.white))


def uci(move):
    return notation(move[0])+notation(move[1])+move[2]


def parse_uci(value):
    if not isinstance(value,str) or not re.fullmatch(r"[a-h][1-8][a-h][1-8][qrbn]?",value):raise ValueError("Invalid UCI")
    return square(value[:2]),square(value[2:4]),value[4:]


def apply(pos,value):
    m=parse_uci(value) if isinstance(value,str) else value
    if m not in legal(pos):raise ValueError("Illegal move")
    return apply_unchecked(pos,m)


def san_move(pos,token):
    token=token.rstrip("+#?!").replace("0","O")
    if token in ("O-O","O-O-O"):
        i=4 if pos.white else 60;j=i+(2 if token=="O-O" else -2)
        candidates=[m for m in legal(pos) if m==(i,j,"")]
    else:
        match=re.fullmatch(r"([KQRBN])?([a-h]?[1-8]?)(x?)([a-h][1-8])(?:=?([QRBN]))?",token)
        if not match:raise ValueError("Unsupported SAN")
        kind,dis,capture,dest,prom=match.groups();j=square(dest);kind=(kind or "P").lower();prom=(prom or "").lower()
        candidates=[]
        for m in legal(pos):
            i,k,q=m
            if k!=j or pos.board[i].lower()!=kind or q!=prom:continue
            was_capture=bool(pos.board[j]) or (kind=="p" and pos.ep==j and i%8!=j%8)
            if bool(capture)!=was_capture:continue
            if any(ch not in notation(i) for ch in dis):continue
            candidates.append(m)
    if len(candidates)!=1:raise ValueError("Ambiguous/illegal SAN")
    return candidates[0]


def pgn_position(pgn,initial_ply):
    # Lichess standard game SAN prefix includes the opponent's last move.
    if not isinstance(pgn,str) or len(pgn)>30000 or type(initial_ply) is not int or not 0<=initial_ply<=1000:
        raise ValueError("Invalid PGN")
    tokens=[]
    for raw in re.sub(r"\{[^}]*\}"," ",pgn).split():
        t=re.sub(r"^\d+\.{1,3}","",raw)
        if t and t not in ("1-0","0-1","1/2-1/2","*","...") and not t.startswith("$"):tokens.append(t)
    count=initial_ply+1
    if len(tokens)<count:raise ValueError("Incomplete PGN")
    pos=fen(START);last=""
    for token in tokens[:count]:
        move=san_move(pos,token);last=uci(move);pos=apply_unchecked(pos,move)
    return pos,last


@dataclass(frozen=True)
class Puzzle:
    id:str
    rating:int
    positions:tuple[Position,...]
    moves:tuple[str,...]
    last:str
    themes:tuple[str,...]
    fetched_at:float
    raw:dict


def puzzle(payload,when=None):
    if not isinstance(payload,dict):raise ValueError("Invalid puzzle")
    p=payload.get("puzzle",{});g=payload.get("game",{})
    ident=p.get("id","");rating=p.get("rating");solution=p.get("solution")
    if type(ident) is not str or not re.fullmatch("[A-Za-z0-9]{1,16}",ident) or type(rating) is not int or not 0<rating<5000 or not isinstance(solution,list) or not 1<=len(solution)<=40 or len(solution)%2==0:
        raise ValueError("Invalid puzzle data")
    if p.get("fen"):
        pos=fen(p["fen"]);last=p.get("lastMove","")
        if last:parse_uci(last)
    else:
        pos,last=pgn_position(g.get("pgn",""),p.get("initialPly"))
    if checked(pos,not pos.white):raise ValueError("Invalid starting position")
    positions=[pos]
    for m in solution:
        pos=apply(pos,m);positions.append(pos)
    themes=tuple(x[:50] for x in (p.get("themes") or [])[:15] if isinstance(x,str))
    fetched_at=time.time() if when is None else float(when)
    if not math.isfinite(fetched_at) or fetched_at<=0:raise ValueError("Invalid puzzle timestamp")
    # Keep only puzzle fields needed for local play, never player data.
    raw={"puzzle":{"id":ident,"rating":rating,"solution":solution,"themes":list(themes),
                   "fen":p.get("fen"),"lastMove":last,"initialPly":p.get("initialPly")},
         "game":{"pgn":g.get("pgn","") if not p.get("fen") else ""}}
    return Puzzle(ident,rating,tuple(positions),tuple(solution),last,themes,fetched_at,raw)


class Session:
    def __init__(self):
        self.puzzle=None
        self.ply=self.mistakes=self.hints=self.hint_stage=0
        self.rev=secrets.randbelow(1<<30)
        self.revealed=False;self.selected=None;self.promotions=();self.wrong=None
        self.message="Načítavam úlohu…";self.error=""

    def load(self,p,progress=None):
        if self.puzzle and self.puzzle.id==p.id:
            if self.puzzle.moves==p.moves and self.puzzle.positions==p.positions:
                self.puzzle=p;self.error="";return
        self.puzzle=p
        self.reset()
        if isinstance(progress,dict) and progress.get("id")==p.id:
            ply=progress.get("ply",0)
            if type(ply) is int and 0<=ply<=len(p.moves) and (ply%2==0 or ply==len(p.moves)):
                self.ply=ply
                for field in ("mistakes","hints"):
                    n=progress.get(field,0)
                    if type(n) is int and 0<=n<=100000:setattr(self,field,n)
                self.revealed=progress.get("revealed") is True
                self.message=("Riešenie zobrazené" if self.revealed else "Vyriešené!") if self.done else "Pokračuj v úlohe"
        self.error=""

    def reset(self):
        self.ply=self.mistakes=self.hints=self.hint_stage=0
        self.revealed=False;self.selected=None;self.promotions=();self.wrong=None
        self.message="Nájdi najlepší ťah";self.rev+=1

    @property
    def pos(self):return self.puzzle.positions[self.ply] if self.puzzle else None
    @property
    def done(self):return bool(self.puzzle and self.ply==len(self.puzzle.moves))

    def progress(self):
        if not self.puzzle:return {}
        return {"id":self.puzzle.id,"ply":self.ply,"mistakes":self.mistakes,"hints":self.hints,"revealed":self.revealed}

    def move(self,m):
        self.rev+=1;self.promotions=();self.wrong=None
        if uci(m)!=self.puzzle.moves[self.ply]:
            self.mistakes+=1;self.message="Skús iný ťah";self.wrong=m[1];return
        self.ply=min(len(self.puzzle.moves),self.ply+2)
        self.selected=None;self.hint_stage=0
        self.message=("Riešenie zobrazené" if self.revealed else "Vyriešené!") if self.done else "Správne! Pokračuj."

    def command(self,action,value=None):
        if not self.puzzle:return
        if action=="reset":self.reset();return
        if self.done:return
        if action=="hint":
            self.hint_stage=min(2,self.hint_stage+1);self.hints+=1;self.rev+=1
            self.message="Vyber zvýraznenú figúrku" if self.hint_stage==1 else "Skús zvýraznené pole"
            return
        if action=="reveal":
            self.revealed=True;self.move(parse_uci(self.puzzle.moves[self.ply]));return
        if action=="promote":
            move=next((m for m in self.promotions if m[2]==value),None)
            if move:self.move(move)
            return
        if action!="square" or type(value) is not int or not 0<=value<64:return
        pos=self.pos;p=pos.board[value]
        self.rev+=1;self.wrong=None;self.promotions=()
        if p and p.isupper()==pos.white:
            self.selected=None if self.selected==value else value;self.message="Vyber cieľové pole" if self.selected is not None else "Nájdi najlepší ťah";return
        if self.selected is None:return
        moves=tuple(m for m in legal(pos) if m[0]==self.selected and m[1]==value)
        if len(moves)>1:self.promotions=moves;self.message="Vyber premenu pešiaka"
        elif moves:self.move(moves[0])
        else:self.message="Neplatný ťah";self.wrong=value

    def snapshot(self):
        if not self.puzzle:return {"available":False,"message":self.error or self.message}
        p=self.puzzle;pos=self.pos
        last=p.moves[self.ply-1] if self.ply else p.last
        hint=parse_uci(p.moves[self.ply]) if self.hint_stage and not self.done else None
        return dict(available=True,id=p.id,rating=p.rating,at=p.fetched_at,board=list(pos.board),white=p.positions[0].white,
                    selected=self.selected,destinations=sorted({m[1] for m in legal(pos) if m[0]==self.selected}) if not self.done and self.selected is not None else [],
                    last=[square(last[:2]),square(last[2:4])] if last else [],wrong=self.wrong,promotions=[m[2] for m in self.promotions],
                    hint=[hint[0]]+( [hint[1]] if self.hint_stage>1 else []) if hint else [],
                    ply=self.ply,total=(len(p.moves)+1)//2,played=(self.ply+1)//2,mistakes=self.mistakes,hints=self.hints,done=self.done,revealed=self.revealed,
                    message=self.message,error=self.error,revision=self.rev,themes=list(p.themes))


def fetch_daily():
    req=Request(URL,headers={"User-Agent":"MeteoSK personal chess puzzle dashboard","Accept":"application/json"})
    with urlopen(req,timeout=12) as res:
        content=res.read(100001)
        if len(content)>100000:raise ValueError("Oversized puzzle")
        return puzzle(json.loads(content))


def run(s,path):
    from ..config import write_private
    path=Path(path)
    try:
        data=json.loads(path.read_text())
        cached=puzzle(data["raw"],float(data["at"]))
        with s.lock:s.chess.load(cached,data.get("progress"));s.chess.error="Uložená úloha · overujem";s.generation+=1
    except (OSError,ValueError,TypeError,KeyError,AttributeError):pass
    due=0.;last=None
    while not s.stop_event.is_set():
        if time.monotonic()>=due:
            try:
                fresh=fetch_daily()
                with s.lock:s.chess.load(fresh);s.generation+=1
                due=time.monotonic()+3600
            except (OSError,ValueError,TypeError,KeyError,AttributeError) as err:
                with s.lock:
                    s.chess.error="Offline · uložená úloha" if s.chess.puzzle else "Lichess nedostupný"
                    s.generation+=1
                due=time.monotonic()+900
        with s.lock:
            p=s.chess.puzzle;progress=s.chess.progress()
            record={"raw":p.raw,"at":p.fetched_at,"progress":progress} if p else None
        if record and record!=last:
            try:write_private(path,json.dumps(record,separators=(",",":")).encode());last=record
            except OSError:pass
        s.chess_wake.wait(2);s.chess_wake.clear()
