#!/usr/bin/env python3
"""Optimux terminal installer."""
import argparse
import curses
import json
import locale
from pathlib import Path
import queue
import textwrap
import threading
import time
import backend


def frame(width,height,system,selected,cursor,message,working=False):
    width=max(72,width);lines=[]
    def add(y,x,text,style='text'):lines.append((y,x,text[:max(0,width-x-2)],style))
    left=4;right=max(37,width//2)
    add(1,left,'OPTIMUX','title');add(2,left,'Linux GPU switching','muted')
    add(1,width-25,'INSTALLER  /  ALPHA','accent')
    add(3,left,'─'*(width-8),'muted')
    for y in range(4,height-8):add(y,max(37,width//2)-3,'│','muted')
    add(4,left,'SELECT COMPONENTS','muted')
    items=[('control','GUI + policy','Controls and policy'),
           ('niri','Prebuilt niri','No local compilation'),
           ('modules','Kernel modules','Existing runtime retained')]
    for index,(key,name,detail) in enumerate(items):
        y=6+index*3;mark='[x]' if key in selected else '[ ]'
        enabled=system['supported'] and (key!='control' or system['runtime']) and key!='modules'
        style='accent' if cursor==index and enabled else 'muted' if not enabled else 'text'
        add(y,left,('› ' if cursor==index else '  ')+mark+' '+name,style)
        add(y+1,left+6,detail[:right-left-12],'muted')
    add(4,right,'SYSTEM','muted')
    rows=[('Distribution',system['distribution']),('Architecture',system['architecture']),('Kernel',system['kernel']),
          ('Runtime','Detected' if system['runtime'] else 'Not installed'),('Release',system.get('version','alpha')),('Kernel rebuild','Never'),('Auto mode','Not enabled by installer')]
    for index,(label,value) in enumerate(rows):add(6+index,right,label+': '+str(value),'text' if index<4 else 'muted')
    add(height-7,left,'STATUS','muted')
    for index,line in enumerate(textwrap.wrap(message,width-10)[:2]):add(height-5+index,left,line,'accent' if working else 'text')
    add(height-2,left,'↑↓  Navigate    SPACE  Select    I  Install    R  Rollback    Q  Exit','muted')
    return lines


def run(screen,args):
    curses.curs_set(0);screen.keypad(True);screen.timeout(100)
    curses.start_color();curses.use_default_colors()
    palette={'text':(252,234),'muted':(244,234),'accent':(82,234),'title':(255,234)}
    if curses.COLORS<256:palette={'text':(7,0),'muted':(7,0),'accent':(2,0),'title':(7,0)}
    styles={}
    for index,(name,(fg,bg)) in enumerate(palette.items(),1):
        curses.init_pair(index,fg,bg);styles[name]=curses.color_pair(index)
    screen.bkgd(' ',styles['text'])
    system=backend.inspect();system['version']=backend.catalog()['tag'];selected={'control'} if system['supported'] and system['runtime'] else {'niri'} if system['supported'] else set()
    cursor=0;working=False;confirm=False;events=queue.Queue()
    message='Choose components. The installer will not restart the session or switch GPUs.'
    def notify(stage,text):events.put((stage,text))
    def worker():
        try:
            completed=backend.install(sorted(selected),args.prefix,notify,not args.no_desktop)
            events.put(('success','; '.join(completed)))
        except Exception as error:events.put(('failure',str(error)))
    while True:
        try:
            while True:
                stage,text=events.get_nowait();message=text
                if stage in ('success','failure'):working=False
        except queue.Empty:pass
        height,width=screen.getmaxyx();screen.erase()
        if width<78 or height<23:
            screen.addnstr(0,0,'Resize the terminal to at least 78 × 23. Q exits.',max(1,width-1))
        else:
            current=('Press Y to install '+', '.join(sorted(selected))+'. N cancels.') if confirm else message
            for y,x,text,style in frame(width,height,system,selected,cursor,current,working):
                if y<height:
                    try:screen.addstr(y,x,text,styles[style]|(curses.A_BOLD if style in ('title','accent') else 0))
                    except curses.error:pass
            if working:
                spinner='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'[int(time.monotonic()*10)%10]
                try:screen.addstr(height-7,width-6,spinner,styles['accent'])
                except curses.error:pass
        screen.refresh();key=screen.getch()
        if working:continue
        if confirm:
            if key in (ord('y'),ord('Y')):
                confirm=False;working=True;threading.Thread(target=worker,daemon=True).start()
            elif key in (ord('n'),ord('N'),27):confirm=False
            continue
        if key in (ord('q'),ord('Q'),27):return
        if key in (curses.KEY_UP,ord('k')):cursor=(cursor-1)%3
        elif key in (curses.KEY_DOWN,ord('j')):cursor=(cursor+1)%3
        elif key==ord(' '):
            component=('control','niri','modules')[cursor]
            available=system['supported'] and component!='modules' and (component!='control' or system['runtime'])
            if available:
                if component in selected:selected.remove(component)
                else:selected.add(component)
            else:message='This component needs a compatible existing runtime or a tested module package.'
        elif key in (ord('i'),ord('I')):
            if selected:confirm=True
            else:message='Select at least one available component.'
        elif key in (ord('r'),ord('R')):
            try:message=backend.rollback(args.prefix)
            except Exception as error:message=str(error)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix',type=Path,default=Path.home()/'.local/lib/optimux')
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--plan',action='store_true')
    parser.add_argument('--no-desktop',action='store_true')
    parser.add_argument('--install',nargs='+',choices=['control','niri'])
    args=parser.parse_args()
    if args.check or args.plan:
        print(json.dumps(dict(system=backend.inspect(),prefix=str(args.prefix),components=backend.catalog()['components'],changes_running_session=False),indent=2));return
    if args.install:
        print(json.dumps(backend.install(args.install,args.prefix,lambda stage,text:print(stage+': '+text),not args.no_desktop)));return
    if not __import__('sys').stdin.isatty():
        parser.error('Interactive installation needs a terminal. Use --check or --install.')
    locale.setlocale(locale.LC_ALL,'');curses.wrapper(lambda screen:run(screen,args))

if __name__=='__main__':main()
