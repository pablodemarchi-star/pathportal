"""Shared results moderation and institution notification, with immutable audit events."""
import json
from datetime import datetime, timezone
from flask import g, has_request_context, session, url_for
from sqlalchemy import event, inspect
from sqlalchemy.orm import Session
from app import db, models as m

MODERATION_ACTION = 'Start the results moderation process for this exam session'
RELEASE_ACTION = 'Admin must release the exam session results and verify that they are visible in the institutions’ respective Sinapsis profiles.'
NOTIFICATION_ACTION = 'Notify the institution that the exam results for this session are now available.'


def actor():
    user = getattr(g, 'current_user', None) if has_request_context() else None
    return (f'{user.full_name} <{user.email}>' if user else session.get('user', 'System') if has_request_context() else 'System')[:250]


def permissions():
    from app.routes import current_action_department, current_user_is_superadmin, user_can_edit
    user = getattr(g, 'current_user', None)
    active = bool(user and user.is_active and user_can_edit('pre_session_control_tower'))
    superadmin = current_user_is_superadmin()
    department = current_action_department()
    return dict(moderate=active and (superadmin or department == 'MANAGEMENT'),
                release=active and (superadmin or department == 'ADMIN'),
                notify=active and (superadmin or department == 'ADMIN'))


def log(value, action, detail=''):
    db.session.add(m.ResultsCommunicationEvent(workflow_id=value.id, actor=actor(), action=action, detail=detail))


def reset(value, reason):
    if value.moderated_at or value.released_at or value.completed_at or json.loads(value.sent or '{}'):
        log(value, 'Workflow reset', reason)
    value.moderated_at = value.moderated_by = value.completed_at = value.completed_by = None
    value.released_at = value.released_by = None
    value.sent = '{}'
    value.signature = ''


def institution_roster(records, by_session, links):
    from app.post_attendance import institution_key
    roster = {}
    for record in records:
        names = [card.name for card in by_session.get(record.id, [])]
        if not any(card.is_main for card in by_session.get(record.id, [])):
            names.insert(0, record.exam_session_name)
        journey_url=links.get(record.id,'')
        for name in names:
            key = institution_key(name)
            if not key:
                continue
            item = roster.setdefault(key, dict(key=key, name=name, sessions=[]))
            if not any(s['id'] == record.id for s in item['sessions']):
                item['sessions'].append(dict(id=record.id, name=record.exam_session_name,
                    date=record.session_date.strftime('%d/%m/%Y'), url=journey_url))
    return sorted(roster.values(), key=lambda item: item['key'])


def message(items):
    plural = len(items) > 1
    names = ', '.join(item['name'] for item in items[:-1]) + (' y ' if plural else '') + items[-1]['name']
    dates = ', '.join(item['date'] for item in items[:-1]) + (' y ' if plural else '') + items[-1]['date']
    links = list(dict.fromkeys(item['url'] for item in items if item['url']))
    return '\n\n'.join([
        '*¡LLEGARON LOS RESULTADOS! – MENSAJE AUTOMÁTICO*', '¡Hola! 👋',
        '¡Tenemos buenas noticias! 🎉 Ya se encuentran disponibles en Sinapsis los resultados de los exámenes internacionales correspondientes a ' +
        (f'las sesiones *{names}, realizadas el {dates}*.' if plural else f'la sesión *{names}, realizada el {dates}*.'),
        'En caso de que tengan estudiantes que hayan rendido en otra sesión, les notificaremos apenas estén disponibles sus resultados.',
        '📄 Les compartimos un PDF tutorial para que puedan acceder a los resultados en Sinapsis e interpretarlos fácilmente.',
        '📲 Además, en la sección *Exam results* del *Session journey* de ' + ('las sesiones' if plural else 'la sesión') +
        ' encontrarán una notificación animada para compartir con su comunidad educativa y anunciar la llegada de los certificados:',
        '\n'.join('👉 ' + link for link in links),
        '¡Felicitaciones por los resultados obtenidos y gracias por seguir confiando en Path Examinations! Nos alegra mucho seguir mejorando nuestros plazos de entrega de resultados y acompañarlos en el crecimiento de sus estudiantes.',
        '¡Sigamos creciendo juntos! 💙\n*Path International Examinations*'])


def contexts(records, base):
    """Build each group once. GETs never create or mutate workflow records."""
    from app.routes import exam_session_concat_component_map
    components = exam_session_concat_component_map()
    ids = {ident for record in records for ident in components.get(record.id, {record.id})}
    members = {r.id:r for r in m.ExamSession.query.filter(m.ExamSession.id.in_(ids)).all()} if ids else {}
    from app.results_tracking import raw_summaries
    missing = [r for ident,r in members.items() if ident not in base]
    base = {**base, **raw_summaries(missing)}
    keys={','.join(map(str,sorted(components.get(record.id,{record.id})))) for record in records}
    workflows = {w.group_key:w for w in m.ResultsCommunication.query.filter(m.ResultsCommunication.group_key.in_(keys)).all()} if keys else {}
    # Batch institution and journey data: the table and My actions must not query once per session.
    by_session={}
    cards=m.AttendanceInstitution.query.filter(m.AttendanceInstitution.exam_session_id.in_(ids)).order_by(m.AttendanceInstitution.id).all() if ids else []
    for card in cards:by_session.setdefault(card.exam_session_id,[]).append(card)
    shares=m.ExamSessionJourneyShare.query.filter(m.ExamSessionJourneyShare.exam_session_id.in_(ids),
        m.ExamSessionJourneyShare.audience=='institution',m.ExamSessionJourneyShare.is_enabled.is_(True),
        m.ExamSessionJourneyShare.revoked_at.is_(None)).order_by(m.ExamSessionJourneyShare.id.desc()).all() if ids else []
    direct={share.exam_session_id:share for share in shares}
    links={}
    for ident in ids:
        share=direct.get(ident) or next((share for share in shares if share.exam_session_id in components.get(ident,{ident})),None)
        if share:links[ident]=url_for('staff.shared_path_session_journey',token=share.token,audience='institution',_external=True)

    groups, result = {}, {}
    for record in records:
        group_ids = sorted(components.get(record.id, {record.id}))
        key = ','.join(map(str, group_ids))
        if key not in groups:
            peers = sorted([members[i] for i in group_ids], key=lambda r:(r.session_date,r.id))
            roster = institution_roster(peers,by_session,links)
            ready = all(base.get(i, {}).get('total', 0) and base[i]['completed'] == base[i]['total'] for i in group_ids)
            signature = json.dumps(dict(members=group_ids, rows=[(i,base[i].get('row_keys', [])) for i in group_ids],
                institutions=[(x['key'],[s['id'] for s in x['sessions']]) for x in roster]), sort_keys=True)
            workflow = workflows.get(key)
            valid = bool(ready and workflow and workflow.signature == signature)
            moderated = bool(valid and workflow.moderated_at)
            released = bool(moderated and workflow.released_at)
            completed = bool(released and workflow.completed_at)
            department = 'MANAGEMENT' if ready and not moderated else 'ADMIN' if moderated and not completed else ''
            groups[key] = dict(key=key,records=peers,roster=roster,ready=ready,signature=signature,workflow=workflow,valid=valid,
                moderated=moderated,released=released,completed=completed,department=department,
                action=MODERATION_ACTION if department=='MANAGEMENT' else (NOTIFICATION_ACTION if released else RELEASE_ACTION) if department=='ADMIN' else '')
        result[record.id] = groups[key]
    return result


def summary(context):
    return dict(communication_ready=context['ready'],communication_department=context['department'],communication_action=context['action'])


def presentation(context):
    value = context['workflow']
    sent = json.loads(value.sent or '{}') if context['released'] else {}
    institutions = []
    for item in context['roster']:
        missing = any(not s['url'] for s in item['sessions'])
        institutions.append(dict(**item, sent=item['key'] in sent, sent_record=sent.get(item['key']),
            message=message(item['sessions']) if not missing else '',
            message_reason='Enable the institution Session journey link before copying this message.' if missing else ''))
    status = 'Completed' if context['completed'] else 'In progress' if sent else 'Not started'
    events = m.ResultsCommunicationEvent.query.filter_by(workflow_id=value.id).order_by(m.ResultsCommunicationEvent.id.desc()).all() if value else []
    # Include history from earlier group compositions without losing traceability after a split/merge.
    previous = m.ResultsCommunication.query.filter(m.ResultsCommunication.group_key!=context['key']).all()
    previous_ids = [w.id for w in previous if set(json.loads(w.member_ids)) & {r.id for r in context['records']}]
    if previous_ids:
        events += m.ResultsCommunicationEvent.query.filter(m.ResultsCommunicationEvent.workflow_id.in_(previous_ids)).all()
    events.sort(key=lambda e:e.id, reverse=True)
    return dict(enabled=context['ready'],revision=value.revision if value else 0,signature=context['signature'],
        sessions=[dict(id=r.id,name=r.exam_session_name,date=r.session_date.strftime('%d/%m/%Y')) for r in context['records']],
        moderated=context['moderated'],released=context['released'],completed=context['completed'],status=status,institutions=institutions,
        permissions=permissions(),department=context['department'],action=context['action'],
        can_complete=bool(context['released'] and institutions and all(item['sent'] for item in institutions)),
        history=[dict(at=e.at.isoformat()+'Z' if e.at.tzinfo is None else e.at.isoformat(),actor=e.actor,action=e.action,detail=e.detail) for e in events])


def mutate(record, fields):
    from flask import abort
    from app.results_tracking import raw_summaries
    context = contexts([record],raw_summaries([record]))[record.id]
    action = fields.get('action')
    allowed = permissions()
    if action not in {'moderate','reopen_moderation','release','reopen_release','message_sent','complete_notifications','reopen_notifications'}:
        raise ValueError('Unknown results communication action.')
    permission = 'moderate' if action in {'moderate','reopen_moderation'} else 'release' if action in {'release','reopen_release'} else 'notify'
    if not allowed[permission]:
        abort(403)
    if not context['ready']:
        raise ValueError('All results for this session and its concatenated sessions must be Completed in Sinapsis.')
    value = context['workflow']
    revision = value.revision if value else 0
    if str(fields.get('revision')) != str(revision) or fields.get('signature') != context['signature']:
        raise ValueError('Results changed. Reload this view before continuing.')
    if not value:
        value = m.ResultsCommunication(group_key=context['key'],member_ids=json.dumps([r.id for r in context['records']]),signature=context['signature'])
        db.session.add(value);db.session.flush()
    if not context['valid']:
        reset(value,'Results or group membership changed.');value.signature=context['signature']
    now = datetime.now(timezone.utc)
    if action == 'moderate':
        if context['moderated']:raise ValueError('Moderation has already been completed.')
        value.moderated_at=now;value.moderated_by=actor();log(value,'Moderation completed')
    elif action == 'reopen_moderation':
        if fields.get('confirmed')!='1':raise ValueError('Confirm reopening moderation and clearing Results release and institution notification marks.')
        reset(value,'Moderation reopened; Results release and institution notifications cleared.');value.signature=context['signature']
    else:
        if not context['moderated']:raise ValueError('Complete results moderation first.')
        sent=json.loads(value.sent or '{}')
        if action=='release':
            if context['released']:raise ValueError('Results release has already been completed.')
            value.released_at=now;value.released_by=actor();log(value,'Results release completed')
        elif action=='reopen_release':
            if not context['released']:raise ValueError('Results release has not been completed.')
            if fields.get('confirmed')!='1':raise ValueError('Confirm reopening Results release and clearing all institution notification marks.')
            value.released_at=value.released_by=value.completed_at=value.completed_by=None
            value.sent='{}';log(value,'Results release reopened','All institution notification marks cleared; moderation preserved.')
        elif not context['released']:
            raise ValueError('Complete Results release before notifying institutions.')
        elif action=='message_sent':
            if context['completed']:raise ValueError('Reopen institution notification before changing sent marks.')
            key=fields.get('institution')
            item=next((item for item in context['roster'] if item['key']==key),None)
            if not item:raise ValueError('Institution no longer belongs to this session group.')
            checked=fields.get('checked')=='1'
            if checked and any(not s['url'] for s in item['sessions']):raise ValueError('Enable the institution Session journey link first.')
            if checked:sent[key]=dict(at=now.isoformat(),actor=actor())
            else:sent.pop(key,None)
            value.sent=json.dumps(sent);log(value,'Message marked sent' if checked else 'Message marked not sent',item['name'])
        elif action=='complete_notifications':
            if not context['roster'] or not all(item['key'] in sent for item in context['roster']):raise ValueError('Mark every institution message as sent before completing this step.')
            if context['completed']:raise ValueError('Institution notification is already completed.')
            value.completed_at=now;value.completed_by=actor();log(value,'Institution notification completed')
        else:
            if fields.get('confirmed')!='1':raise ValueError('Confirm reopening institution notification.')
            value.completed_at=value.completed_by=None
            value.sent='{}';log(value,'Institution notification reopened','All Message sent marks cleared.')
    # Even no-op attempts participate in optimistic concurrency control.
    value.revision += 1
    db.session.commit()


def concat_ids(raw):
    try:
        items=json.loads(raw or '[]')
    except (TypeError,ValueError):
        return set()
    return {int(item) for item in items if str(item).isdigit()} if isinstance(items,list) else set()


def live_components(orm):
    """Resolve current in-memory edits; SQL scalar queries still see the old graph before flush."""
    records=[r for r in orm.query(m.ExamSession).all() if r not in orm.deleted]
    graph={r.id:set() for r in records}
    for record in records:
        for ident in concat_ids(record.concat_session_ids) & graph.keys():
            graph[record.id].add(ident);graph[ident].add(record.id)
    result={}
    for ident in graph:
        if ident in result:continue
        found=set();pending=[ident]
        while pending:
            item=pending.pop()
            if item in found:continue
            found.add(item);pending.extend(graph[item]-found)
        for item in found:result[item]=found
    return result


@event.listens_for(Session,'before_flush')
def invalidate_changed_prerequisites(orm, flush_context, instances):
    """Invalidate in the same transaction as a prerequisite regression, even if it is later restored."""
    affected=set();topology=set()
    for obj in list(orm.dirty)+list(orm.deleted)+list(orm.new):
        deleted=obj in orm.deleted
        if isinstance(obj,m.DigitalisationProcessRow):
            if deleted or obj in orm.new or any(inspect(obj).attrs[k].history.has_changes() for k in ('marking_status','status','exam_session_id','bundle_id')):
                affected.add(obj.exam_session_id)
        elif isinstance(obj,m.OnlineResultsMarking):
            if deleted or obj in orm.new or inspect(obj).attrs.status.history.has_changes():
                affected.add(obj.exam_session_id)
        elif isinstance(obj,m.ExamSession):
            if deleted:affected.add(obj.id)
            elif obj in orm.new:
                affected.update(concat_ids(obj.concat_session_ids))
            elif inspect(obj).attrs.concat_session_ids.history.has_changes():
                topology.add(obj.id)
                history=inspect(obj).attrs.concat_session_ids.history
                for raw in list(history.deleted)+list(history.added):topology.update(concat_ids(raw))
        elif isinstance(obj,m.DigitalisationBundleSession):
            affected.add(obj.exam_session_id)
        elif isinstance(obj,m.DigitalisationBundle):
            if deleted or inspect(obj).attrs.deleted.history.has_changes() or inspect(obj).attrs.shipped_at.history.has_changes():
                affected.update(i.exam_session_id for i in orm.query(m.DigitalisationBundleSession).filter_by(bundle_id=obj.id))
        elif isinstance(obj,m.AttendanceInstitution):
            # Attendance may materialise the same main institution already represented by our fallback.
            if obj in orm.new and obj.is_main:
                from app.post_attendance import institution_key
                record=orm.get(m.ExamSession,obj.exam_session_id)
                if record and institution_key(obj.name)==institution_key(record.exam_session_name):continue
            if deleted or obj in orm.new or any(inspect(obj).attrs[k].history.has_changes() for k in ('name','exam_session_id')):affected.add(obj.exam_session_id)
    affected.discard(None)
    if not affected and not topology:return
    current_groups=live_components(orm) if topology else {}
    for value in orm.query(m.ResultsCommunication).all():
        members=set(json.loads(value.member_ids))
        topology_changed=bool(topology & members) and any(current_groups.get(ident,set())!=members for ident in members)
        if affected & members or topology_changed:
            reset(value,'Results, institutions or concatenated session membership changed.')


def action_rows(year, department):
    from sqlalchemy import extract
    from app.results_tracking import raw_summaries
    from app.post_attendance import local_today
    records=m.ExamSession.query.filter(m.ExamSession.format.in_({'Onsite','Online','Online at exam centre'}),extract('year',m.ExamSession.session_date)==year,
                                      m.ExamSession.session_date<=local_today()).all()
    groups=contexts(records,raw_summaries(records))
    rows=[];seen=set()
    for record in records:
        ctx=groups[record.id]
        if ctx['key'] in seen or ctx['department']!=department:continue
        seen.add(ctx['key'])
        action=dict(description=ctx['action'],department=department,overdue=False,risk=False,preserve_period=False)
        rows.append(dict(id='results_communication:'+ctx['key'],session=record,sessions=ctx['records'],view={'session':record},
            section='results',section_label='Results',actions=[action],
            url=url_for('staff.pre_session_control_tower' if record.format=='Onsite' else 'staff.pre_online_session_control_tower',
                        view='post',session_year=year,open_results=record.id),**action))
    return rows


def concatenation_reset_warning(selected_ids, record=None):
    """Use the planner's existing confirmation flow before resetting recorded work."""
    from app.routes import monthly_unified_total_session_ids, prospective_concat_sessions
    old=monthly_unified_total_session_ids(record) if record else set()
    related=prospective_concat_sessions(selected_ids,record)
    new={item.id for item in related} | ({record.id} if record else set())
    if old==new:return ''
    affected=old | new
    for value in m.ResultsCommunication.query.all():
        if affected & set(json.loads(value.member_ids)) and (value.moderated_at or value.released_at or value.completed_at or json.loads(value.sent or '{}')):
            return 'Changing concatenated session membership will reset results moderation, Results release and all institution notification marks for the affected sessions. The activity history will be preserved.'
    return ''
