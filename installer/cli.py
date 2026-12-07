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
from collections import deque
import re


def frame(width,height,system,selected,cursor,message,working=False):
    width=max(72,width);lines=[]
    def add(y,x,text,style='text'):lines.append((y,x,text[:max(0,width-x-2)],style))
    left=4;right=max(37,width//2)
    add(1,left,'OPTIMUX','title');add(2,left,'Linux GPU switching','muted')
    add(1,width-25,'INSTALLER  /  ALPHA','accent')
    add(3,left,'─'*(width-8),'muted')
    for y in range(4,height-8):add(y,max(37,width//2)-3,'│','muted')
    add(4,left,'SELECT COMPONENTS','muted')
    name=system.get('selected_compositor') or 'Select compositor (C)'
    items=[('control','GUI + policy','Source build' if system.get('source') else 'Verified release'),
           ('compositor',('Patched '+name) if name in ('niri','kwin') else name,'Additional login session'),
           ('modules','Driver/module runtime','DKMS + matching initramfs' if system.get('source') else 'Select source mode')]
    for index,(key,name,detail) in enumerate(items):
        y=6+index*3;mark='[x]' if key in selected else '[ ]'
        enabled=system.get('install_plan',{}).get('components',{}).get(key,{}).get('available',False)
        style='accent' if cursor==index and enabled else 'muted' if not enabled else 'text'
        add(y,left,('› ' if cursor==index else '  ')+mark+' '+name,style)
        add(y+1,left+6,detail[:right-left-12],'muted')
    add(4,right,'SYSTEM','muted')
    rows=[('Distribution',system['distribution']),('Architecture',system['architecture']),('Kernel',system['kernel']),
          ('Runtime','Verified' if system['runtime'] else 'Missing / mismatched'),('Compositor',system.get('selected_compositor') or 'Choose with C'),('Source' if system.get('source') else 'Release',system.get('version','alpha')),('Kernel rebuild','Never'),('Auto mode','Not enabled by installer')]
    for index,(label,value) in enumerate(rows):add(6+index,right,label+': '+str(value),'text' if index<4 else 'muted')
    add(height-7,left,'STATUS','muted')
    for index,line in enumerate(textwrap.wrap(message,width-10)[:2]):add(height-5+index,left,line,'accent' if working else 'text')
    add(height-2,left,'↑↓ Move  SPACE Select  C Desktop S Source I Install  R Control rollback Q Quit','muted')
    return lines


def log_rows(lines,width):
    rows=[]
    for line in lines:
        clean=re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]','',line)
        clean=''.join(c for c in clean.expandtabs(4) if c.isprintable())
        rows.extend(textwrap.wrap(clean,max(1,width)) or [''])
    return rows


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
    system=installer_state(args)
    selected=default_selection(system)
    cursor=0;working=False;confirm=False;events=queue.Queue(maxsize=1000)
    logs=deque(maxlen=1000);show_logs=False;scroll=0
    message='Choose components. The installer will not restart the session or switch GPUs.'
    def notify(stage,text):events.put((stage,text))
    def worker():
        try:
            completed=install_selected(selected,args,notify)
            events.put(('success','; '.join(completed)))
        except Exception as error:events.put(('failure',str(error)))
    while True:
        try:
            for _ in range(200):
                stage,text=events.get_nowait()
                logs.extend(str(text).splitlines() or [''])
                if stage!='log':message=text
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
            if show_logs:
                rows=log_rows(logs,width-10);capacity=max(1,height-13)
                scroll=min(scroll,max(0,len(rows)-capacity))
                end=len(rows)-scroll;visible=rows[max(0,end-capacity):end]
                for y in range(4,height-8):screen.move(y,2);screen.clrtoeol()
                screen.addnstr(4,4,'LIVE INSTALL LOG  |  PgUp/PgDn scroll  End follows  L menu',width-8,styles['accent'])
                for y,line in enumerate(visible,6):
                    screen.addnstr(y,4,line,width-8,styles['text'])
            if working:
                spinner='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'[int(time.monotonic()*10)%10]
                try:screen.addstr(height-7,width-6,spinner,styles['accent'])
                except curses.error:pass
        screen.refresh();key=screen.getch()
        if key in (ord('l'),ord('L')) and logs:
            show_logs=not show_logs;continue
        if show_logs:
            if key==curses.KEY_PPAGE:scroll+=max(1,height-13);continue
            if key==curses.KEY_NPAGE:scroll=max(0,scroll-max(1,height-13));continue
            if key==curses.KEY_HOME:scroll=1000000;continue
            if key==curses.KEY_END:scroll=0;continue
        if working:continue
        if width<78 or height<23:
            confirm=False
            if key in (ord('q'),ord('Q'),27):return
            continue
        if confirm:
            if key in (ord('y'),ord('Y')):
                confirm=False
                try:
                    curses.def_prog_mode();curses.endwin()
                    authorize(selected,args)
                except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
                    message=str(error)
                else:
                    logs.clear();show_logs=True;scroll=0
                    working=True;threading.Thread(target=worker,daemon=False).start()
                finally:
                    curses.reset_prog_mode();screen.refresh()
            elif key in (ord('n'),ord('N'),27):confirm=False
            continue
        if key in (ord('q'),ord('Q'),27):return
        if key in (curses.KEY_UP,ord('k')):cursor=(cursor-1)%3
        elif key in (curses.KEY_DOWN,ord('j')):cursor=(cursor+1)%3
        elif key==ord(' '):
            component=('control','compositor','modules')[cursor]
            available=system['install_plan']['components'][component]['available']
            if available:
                if component in selected:selected.remove(component)
                else:selected.add(component)
            else:message='; '.join(system['install_plan']['components'][component]['issues'])
        elif key in (ord('s'),ord('S')):
            args.source=not args.source;system=installer_state(args);selected=default_selection(system)
            message='Source build' if args.source else 'Published release'
        elif key in (ord('c'),ord('C')):
            args.compositor={'auto':'niri','niri':'kwin','kwin':'auto'}[args.compositor]
            system=installer_state(args);selected=default_selection(system)
            message='Selected '+str(system['selected_compositor'] or 'auto')
        elif key in (ord('i'),ord('I')):
            if selected:confirm=True
            else:message='Select at least one available component.'
        elif key in (ord('r'),ord('R')):
            try:message=backend.rollback(args.prefix)
            except Exception as error:message=str(error)


def installer_state(args):
    proposed=backend.plan(source=args.source,compositor=args.compositor)
    system=proposed['system']
    import source
    system.update(version='Git '+source.revision(backend.ROOT)[:12] if args.source else backend.catalog()['tag'],
        source=args.source,selected_compositor=proposed['compositor'],install_plan=proposed)
    # Keep the serialized plan acyclic.
    proposed['system']={k:v for k,v in system.items() if k!='install_plan'}
    return system


def default_selection(system):
    items=system['install_plan']['components']
    selected={'control'} if items['control']['available'] else set()
    if system.get('source') and items['modules']['available'] and not system.get('runtime'):
        selected.add('modules')
    if system.get('source') and items['compositor']['available']:
        selected.add('compositor')
    return selected


def plain(args):
    system=installer_state(args);selected=default_selection(system)
    print('OPTIMUX installer - text mode')
    print(f"System: {system['distribution']} {system['architecture']}; kernel {system['kernel']}")
    if not system['supported']:
        print('Supported host: Arch Linux x86-64. No changes made.');return 1
    while True:
        print('Compositor: '+str(system['selected_compositor'] or 'select with C'))
        for number,key in enumerate(('control','compositor','modules'),1):
            record=system['install_plan']['components'][key]
            print(str(number)+' ['+('x' if key in selected else ' ')+'] '+key+
                ('' if record['available'] else ' - '+'; '.join(record['issues'])))
        try:choice=input('1/2/3 toggle, C compositor, S source/release, I install, R control rollback, Q quit: ').strip().lower()
        except EOFError:return 0
        if choice in ('q','quit','exit'):return 0
        if choice=='s':
            args.source=not args.source;system=installer_state(args);selected=default_selection(system)
        elif choice=='c':
            try:value=input('Compositor [auto/niri/kwin]: ').strip().lower()
            except EOFError:return 0
            if value not in ('auto','niri','kwin'):print('Unknown compositor');continue
            args.compositor=value;system=installer_state(args);selected=default_selection(system)
        elif choice in ('1','2','3'):
            component=('control','compositor','modules')[int(choice)-1]
            record=system['install_plan']['components'][component]
            if not record['available']:print('; '.join(record['issues']));continue
            if component in selected:selected.remove(component)
            else:selected.add(component)
        elif choice=='i':
            if not selected:print('Select an available component.');continue
            try:answer=input('Install '+', '.join(sorted(selected))+'? [y/N] ').strip().lower()
            except EOFError:return 0
            if answer!='y':continue
            try:
                authorize(selected,args)
                print('; '.join(install_selected(selected,args,lambda a,b:print(b if a=='log' else a+': '+b,flush=True))))
            except Exception as error:print('Installation failed: '+str(error),file=sys.stderr)
        elif choice=='r':
            try:print(backend.rollback(args.prefix))
            except Exception as error:print('Rollback failed: '+str(error),file=sys.stderr)


def authorize(selected,args):
    proposed=backend.plan(selected,source=args.source,compositor=args.compositor)
    if proposed['blockers']:raise RuntimeError('; '.join(proposed['blockers']))
    if proposed['requires_privilege'] and os.geteuid()!=0:
        if sys.stdin.isatty() and __import__('shutil').which('sudo'):
            subprocess.run(['sudo','-v'],check=True)
        else:
            backend.compositors.privilege_command([sys.executable,'--version'])


def install_selected(selected,args,notify):
    return backend.install_selection(sorted(selected),args.prefix,notify,not args.no_desktop,
        source=args.source,compositor=args.compositor)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compositor',choices=('auto','niri','kwin'),default='auto',help='Auto-detect the active desktop, or choose explicitly in a TTY')
    parser.add_argument('--source',action='store_true',default=True,help='Build this checkout (default), without release downloads')
    parser.add_argument('--release',dest='source',action='store_false',help='Use only published release components')
    parser.add_argument('--prefix',type=Path,default=Path.home()/'.local/lib/optimux')
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--plan',action='store_true')
    parser.add_argument('--no-desktop',action='store_true')
    parser.add_argument('--install',nargs='+',choices=['all','control','compositor','niri','kwin','modules'])
    parser.add_argument('--plain',action='store_true',help='Use the text menu without curses')
    args=parser.parse_args(argv)
    if args.check or args.plan:
        proposed=backend.plan(args.install,source=args.source,compositor=args.compositor)
        proposed.update(prefix=str(args.prefix),install_source='checkout' if args.source else backend.catalog()['tag'])
        print(json.dumps(proposed,indent=2));return
    if args.install:
        authorize(args.install,args)
        print(json.dumps(install_selected(args.install,args,lambda stage,text:print(text if stage=='log' else stage+': '+text,flush=True))));return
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
