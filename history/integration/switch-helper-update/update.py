from pathlib import Path
p=Path('/opt/optimus-manual/bin/switch-test')
s=p.read_text()
s=s.replace('ROOT = Path(__file__).resolve().parent.parent','VERIFY_VISIBLE = False\n\nROOT = Path(__file__).resolve().parent.parent')
s=s.replace("def yes(prompt, timeout=20):\n", "def yes(prompt, timeout=20):\n    if not VERIFY_VISIBLE:\n        return True\n")
for field in ('live_input','recovery_frame','visible_frame'):
    s=s.replace("report['operator_confirmed_"+field+"'] = True", "report['operator_confirmed_"+field+"'] = VERIFY_VISIBLE")
s=s.replace("report['recovery_claimed'] = True", "report['recovery_claimed'] = VERIFY_VISIBLE")
s=s.replace("report['physical_handoff_claimed'] = True", "report['physical_handoff_claimed'] = VERIFY_VISIBLE")
s=s.replace("report['result'] = 'physical_manual_route_confirmed'", "report['result'] = ('physical_manual_route_confirmed' if VERIFY_VISIBLE\n                        else 'software_route_settled_visibility_unverified')")
s=s.replace("print(f'Confirmed {target} scanout with the same compositor process and retained windows.')", "print(f'{target} route settled with the same compositor process and retained windows.'\n          + (' Visible image and input confirmed.' if VERIFY_VISIBLE else ' Visible image and input need your independent check.'))")
s=s.replace("print(f'The requested switch failed. Source {source} and live input were restored in the same session.')", "print(f'The requested switch failed. Source {source} route settled in the same session.'\n                  + (' Image and input confirmed.' if VERIFY_VISIBLE else ' Image and input unverified.'))")
start=s.index("    print('READ BEFORE SWITCHING:")
end=s.index('    deadline = time.monotonic() + 3', start)
s=s[:start]+'''    if VERIFY_VISIBLE:
        print('During the frozen image, type yes then Enter if the target image is visible.', flush=True)
        print('If black/corrupt, wait for guarded source recovery, then confirm the restored image.', flush=True)
    else:
        print('Switching without terminal confirmation. Rendering resumes after software adoption.', flush=True)
        print('Automatic acknowledgement does not verify the physical image or input.', flush=True)
    time.sleep(0.3)
'''+s[end:]
s=s.replace('def main():\n', 'def main():\n    global VERIFY_VISIBLE\n')
s=s.replace("    args = parser.parse_args()", "    parser.add_argument('--verify-visible', action='store_true',\n                        help='Ask for visible-frame and live-input confirmation (optional physical validation).')\n    args = parser.parse_args()\n    VERIFY_VISIBLE = args.verify_visible")
s=s.replace('    if not sys.stdin.isatty():','    if VERIFY_VISIBLE and not sys.stdin.isatty():')
s=s.replace("report = {'result': 'incomplete', 'physical_handoff_claimed': False}", "report = {'result': 'incomplete', 'physical_handoff_claimed': False,\n              'confirmation_mode': 'operator' if VERIFY_VISIBLE else 'automatic_software_ack',\n              'operator_confirmed_visible_frame': False, 'operator_confirmed_live_input': False}")
compile(s,str(p),'exec')
Path('/mnt/files/optimus-research/switch-helper-update/switch-test').write_text(s)
