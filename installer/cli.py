#!/usr/bin/env python3
"""Optimux terminal installer."""
import argparse
try:
    import curses
except ImportError:
    curses=None
import os
import sys
import subprocess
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
        enabled=system['supported'] and (key!='control' or system['runtime']) and key!='modules' and (not system.get('source') or key=='control')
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
    try:curses.curs_set(0)
    except curses.error:pass
    screen.keypad(True);screen.timeout(100)
    colors=False
    try:
        if curses.has_colors():
            curses.start_color();colors=True
    except curses.error:pass
    palette={'text':(252,234),'muted':(244,234),'accent':(82,234),'title':(255,234)}
    if not colors or curses.COLORS<256:palette={'text':(7,0),'muted':(7,0),'accent':(2,0),'title':(7,0)}
    styles={}
    for index,(name,(fg,bg)) in enumerate(palette.items(),1):
        styles[name]=0
        if colors:
            try:
                curses.init_pair(index,fg,bg);styles[name]=curses.color_pair(index)
            except curses.error:pass
    screen.bkgd(' ',styles['text'])
    system=backend.inspect();system['version']='Git checkout' if args.source else backend.catalog()['tag'];system['source']=args.source;selected={'control'} if system['supported'] and system['runtime'] else {'niri'} if system['supported'] and not args.source else set()
    cursor=0;working=False;confirm=False;events=queue.Queue()
    message='Choose components. The installer will not restart the session or switch GPUs.'
    def notify(stage,text):events.put((stage,text))
    def worker():
        try:
            completed=install_selected(selected,args,notify)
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
            try:screen.addnstr(0,0,'Resize the terminal to at least 78 x 23. Q exits.',max(0,width-1))
            except curses.error:pass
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
        if width<78 or height<23:
            confirm=False
            if key in (ord('q'),ord('Q'),27):return
            continue
        if confirm:
            if key in (ord('y'),ord('Y')):
                confirm=False;working=True;threading.Thread(target=worker,daemon=False).start()
            elif key in (ord('n'),ord('N'),27):confirm=False
            continue
        if key in (ord('q'),ord('Q'),27):return
        if key in (curses.KEY_UP,ord('k')):cursor=(cursor-1)%3
        elif key in (curses.KEY_DOWN,ord('j')):cursor=(cursor+1)%3
        elif key==ord(' '):
            component=('control','niri','modules')[cursor]
            available=system['supported'] and component!='modules' and (not args.source or component=='control') and (component!='control' or system['runtime'])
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


def plain(args):
    system=backend.inspect()
    selected={'control'} if system['supported'] and system['runtime'] else {'niri'} if system['supported'] and not args.source else set()
    print('OPTIMUX installer - text mode')
    print(f"System: {system['distribution']} {system['architecture']}; kernel {system['kernel']}")
    if not system['supported']:
        print('This binary release supports Arch Linux x86-64. No changes made.')
        return 1
    while True:
        print('1 [%s] GUI + policy   2 [%s] Prebuilt niri' % ('x' if 'control' in selected else ' ', 'x' if 'niri' in selected else ' '))
        try:choice=input('1/2 toggle, I install, R rollback, Q quit: ').strip().lower()
        except EOFError:return 0
        if choice in ('q','quit','exit'):return 0
        if choice in ('1','2'):
            component='control' if choice=='1' else 'niri'
            if args.source and component!='control':
                print('Source mode builds control userspace only.');continue
            if component=='control' and not system['runtime']:
                print('GUI + policy requires a compatible existing runtime.');continue
            if component in selected:selected.remove(component)
            else:selected.add(component)
        elif choice=='i':
            if not selected:print('Select at least one component.');continue
            try:answer=input('Install '+', '.join(sorted(selected))+'? [y/N] ').strip().lower()
            except EOFError:return 0
            if answer!='y':continue
            try:
                result=install_selected(selected,args,lambda stage,text:print(stage+': '+text,flush=True))
                print('; '.join(result))
            except Exception as error:print('Installation failed: '+str(error),file=sys.stderr)
        elif choice=='r':
            try:print(backend.rollback(args.prefix))
            except Exception as error:print('Rollback failed: '+str(error),file=sys.stderr)


def install_selected(selected,args,notify):
    action = backend.install_source if args.source else backend.install
    return action(sorted(selected),args.prefix,notify,not args.no_desktop)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',action='store_true',help='Build GUI and policy from this checkout, without release downloads')
    parser.add_argument('--prefix',type=Path,default=Path.home()/'.local/lib/optimux')
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--plan',action='store_true')
    parser.add_argument('--no-desktop',action='store_true')
    parser.add_argument('--install',nargs='+',choices=['control','niri'])
    parser.add_argument('--plain',action='store_true',help='Use the text menu without curses')
    args=parser.parse_args(argv)
    if args.check or args.plan:
        print(json.dumps(dict(system=backend.inspect(),prefix=str(args.prefix),components=({'control':{'build_from_checkout':True}} if args.source else backend.catalog()['components']),install_source='checkout' if args.source else backend.catalog()['tag'],changes_running_session=False),indent=2));return
    if args.install:
        print(json.dumps(install_selected(args.install,args,lambda stage,text:print(stage+': '+text))));return
    if not __import__('sys').stdin.isatty():
        parser.error('Interactive installation needs a terminal. Use --check or --install.')
    try:locale.setlocale(locale.LC_ALL,'')
    except locale.Error:locale.setlocale(locale.LC_ALL,'C')
    if args.plain or curses is None or os.environ.get('TERM','') in ('','dumb') or not sys.stdout.isatty():return plain(args)
    try:return curses.wrapper(lambda screen:run(screen,args))
    except curses.error as error:
        if any(t is not threading.main_thread() and not t.daemon for t in threading.enumerate()):
            print('Terminal failed; waiting for the active installation to finish.',file=sys.stderr)
            for thread in threading.enumerate():
                if thread is not threading.main_thread() and not thread.daemon:thread.join()
            return 1
        print('Terminal setup unavailable; opening the text menu: '+str(error),file=sys.stderr)
        return plain(args)

if __name__=='__main__':
    try:raise SystemExit(main() or 0)
    except KeyboardInterrupt:
        print('Interrupted. Any active installation is allowed to finish.',file=sys.stderr)
        raise SystemExit(130)
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        print('Optimux installer: '+str(error),file=sys.stderr)
        raise SystemExit(1)
