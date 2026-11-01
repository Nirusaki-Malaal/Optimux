"""Shared commissioning checks for compositor adapters."""

def validate_reports(reports, current):
    if not isinstance(reports,list) or len(reports)!=2:raise ValueError('Commissioning needs both GPU route reports')
    routes=set()
    for report in reports:
        if not isinstance(report,dict):raise ValueError('Verification reports must be objects')
        if report.get('error'):raise ValueError('Verification report contains an error')
        if report.get('result')!='physical_manual_route_confirmed' or report.get('physical_handoff_claimed') is not True:
            raise ValueError('Reports must include actual operator-visible image/input confirmation; software-only reports do not qualify')
        if report.get('operator_confirmed_visible_frame') is not True or report.get('operator_confirmed_live_input') is not True:
            raise ValueError('Visible image and input confirmation is missing')
        if any(report.get(k)!=current['boot_id'] for k in ('boot_id_before','boot_id_after')):
            raise ValueError('Verification reports are from a different boot')
        if any(report.get(k)!=current['pid'] for k in ('compositor_pid_before','compositor_pid_after')):
            raise ValueError('Verification reports are from a different compositor session')
        if report.get('kernel')!=current['kernel']:raise ValueError('Verification kernel differs')
        routes.add(report.get('target'))
    roles=current.get('route_roles',{'integrated':'intel','discrete':'nvidia'})
    expected={roles.get('integrated'),roles.get('discrete')}
    if len(expected)!=2 or None in expected or routes!=expected:raise ValueError('Both physical directions must be verified')

