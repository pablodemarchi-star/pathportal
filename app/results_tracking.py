"""Session result records and shared communication readiness."""
from flask import url_for
from sqlalchemy import and_
from app import db, models as m

ACTION_GROUPS = [
    ('digitisation', 'Digitisation & closed-ended marking'),
    ('results_file', 'Results file preparation'),
    ('sinapsis_upload', 'Sinapsis upload'),
]


def next_action(marking, results):
    title, lead, detail, kind, owner, lead_first = 'NEXT ACTION', '', '', '', 'company', True
    if marking == 'Pending':
        kind='digitisation'; lead='The digitalisation company must begin digitising the exam papers and marking the closed-ended tasks.'
    elif marking == 'In progress':
        kind='digitisation'; title='ACTION IN PROGRESS'
        lead='The digitalisation company is currently digitising the exam papers and marking the closed-ended tasks.'
    elif marking == 'Partially completed':
        owner='MANAGEMENT'; lead='Management must now proceed with marking the open-ended tasks.'
        detail='The digitalisation company has finished digitising the exam papers and marking the closed-ended tasks.'
    elif marking == 'Completed' and results == 'Pending':
        kind='results_file'; lead_first=False; detail='All marks have been assigned.'
        lead='The digitalisation company must now transfer the final results to the Import results file for Sinapsis.'
    elif marking == 'Completed' and results == 'Completed':
        kind='sinapsis_upload'; lead_first=False; detail='All marks are ready.'
        lead='The digitalisation company must now upload the Results import file to Sinapsis.'
    elif marking == 'Completed' and results == 'Completed in Sinapsis':
        owner=''; title='PROCESS COMPLETED'; detail='All marking and results processing procedures have been completed.'
    else:
        owner=''; title='STATUS NEEDS REVIEW'; detail='Review this record in Digitalisation process.'
    return dict(title=title, lead=lead, detail=detail, kind=kind, owner=owner, lead_first=lead_first)


def pending_groups(rows):
    groups={key:dict(key=key,label=label,items=[]) for key,label in ACTION_GROUPS}
    for row in rows:
        action=next_action(row['marking_status'],row['status'])
        if action['owner']=='company' and action['kind']:
            groups[action['kind']]['items'].append(dict(row_id=row['id'],name=row['name'],module=row['module'],**action))
    return [group for group in groups.values() if group['items']]


def progress(rows):
    completed=sum(row['status']=='Completed in Sinapsis' and row['marking_status']=='Completed' for row in rows)
    modules=[row['module'] for row in rows if row['marking_status']=='Partially completed']
    started=any(row['marking_status']!='Pending' or row['status']!='Pending' for row in rows)
    return dict(gate='SEMI-UNBLOCKED' if started else 'BLOCKED',enabled=started,total=len(rows),completed=completed,management_modules=modules,
                management_action='Proceed with open-ended task marking' + (': '+', '.join(modules) if modules else ''),
                status='Completed' if rows and completed==len(rows) else 'In progress' if any(row['marking_status']!='Pending' or row['status']!='Pending' for row in rows) else 'Pending')


def raw_summaries(records):
    records=list(records)
    from app.online_results import FORMATS, raw_summaries as online_summaries
    online=online_summaries([record for record in records if record.format in FORMATS])
    ids=[record.id for record in records if record.format not in FORMATS]
    rows=(db.session.query(m.DigitalisationProcessRow).join(m.DigitalisationBundle)
          .join(m.DigitalisationBundleSession,and_(m.DigitalisationBundleSession.bundle_id==m.DigitalisationProcessRow.bundle_id,
                m.DigitalisationBundleSession.exam_session_id==m.DigitalisationProcessRow.exam_session_id))
          .filter(m.DigitalisationProcessRow.exam_session_id.in_(ids),m.DigitalisationBundle.deleted.is_(False),
                  m.DigitalisationBundle.shipped_at.isnot(None))
          .order_by(m.DigitalisationProcessRow.exam_session_id,m.DigitalisationProcessRow.module_group.desc()).all()) if ids else []
    import json
    by_session={ident:[] for ident in ids}
    for row in rows:
        by_session[row.exam_session_id].append(dict(id=row.id,status=row.status,marking_status=row.marking_status,module=json.loads(row.snapshot)['module']))
    return {**{ident:dict(**progress(items),row_keys=sorted(str(item['id']) for item in items)) for ident,items in by_session.items()}, **online}


def summaries(records):
    from app.results_communication import contexts, summary
    records=list(records)
    base=raw_summaries(records)
    groups=contexts(records,base)
    for ident,data in base.items():
        data.update(summary(groups[ident]))
        if groups[ident]['ready']:data['gate']='UNBLOCKED'
        if groups[ident]['completed']:
            data['status']='Completed'
        elif data['status']=='Completed':
            data['status']='In progress'
    return base


def presentation(record):
    from app.online_results import FORMATS, presentation as online_presentation
    if record.format in FORMATS:
        return online_presentation(record)
    from app.digitalisation_process import row_data, safe_url
    from app.digitalisation_bundles import code
    bundle=(m.DigitalisationBundle.query.join(m.DigitalisationBundleSession)
            .filter(m.DigitalisationBundleSession.exam_session_id==record.id,m.DigitalisationBundle.deleted.is_(False))
            .order_by(m.DigitalisationBundle.id.desc()).first())
    rows=[]
    if bundle and bundle.shipped_at:
        for row in m.DigitalisationProcessRow.query.filter_by(bundle_id=bundle.id,exam_session_id=record.id).order_by(m.DigitalisationProcessRow.module_group.desc()).all():
            data=row_data(row,False,False)
            data['action']=next_action(data['marking_status'],data['status'])
            # This endpoint never exposes mutation controls or internal reopening capabilities.
            for key in ['can_edit','can_complete','can_reopen','external_open','revision']:
                data.pop(key,None)
            rows.append(data)
    from app.results_communication import contexts, presentation as communication_view
    data=summaries([record])[record.id]
    communication=communication_view(contexts([record],{record.id:data})[record.id])
    return dict(communication=communication,id=record.id,name=record.exam_session_name,date=record.session_date.strftime('%d/%m/%Y'),rows=rows,
        bundle_code=code(bundle) if bundle else '',
        bundle_url=url_for('staff.pre_session_control_tower',view='post',session_year=bundle.year,
                           open_digitalisation_bundle=bundle.id) if bundle else '',
        folder=next((safe_url(row.get('folder')) for row in rows if safe_url(row.get('folder'))),safe_url(record.digitalised_exams_url)),
        **data)
