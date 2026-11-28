"""My Sermon Library · Streamlit interface for the installed Supabase schema."""
import os
from datetime import date
import streamlit as st
from library_core import (API, LibraryError, SessionExpired, TABLES, MAX_FILE,
    joined_history, prior_preachings, counts, find_matches, safe_link,
    csv_export, HISTORY_CSV, make_backup)

st.set_page_config(page_title='My Sermon Library', page_icon='📖', layout='wide')

PAGES = ['Dashboard', 'Sermon Library', 'Church Directory', 'Preaching History',
         'Upcoming Engagements', 'Search', 'Backup & Export']
SERMON_FIELDS = ['title', 'scripture', 'supporting_scriptures', 'topic', 'series', 'description',
                 'outline', 'manuscript', 'notes']
CHURCH_FIELDS = ['name', 'address', 'city', 'state', 'postal_code', 'country', 'pastor', 'email', 'phone', 'website', 'notes']


def setting(name):
    try:
        return st.secrets[name]
    except (KeyError, FileNotFoundError):
        return os.environ.get(name, '')


def flash(message):
    st.session_state.notice = message
    st.session_state.pop('backup_result', None)
    st.rerun()


def clear_private_state():
    for key in list(st.session_state.keys()):
        del st.session_state[key]


def display_rows(records, columns, empty='No records yet.'):
    if not records:
        st.info(empty)
        return
    st.dataframe([{label: r.get(key) if r.get(key) is not None else '' for key, label in columns} for r in records],
                 hide_index=True, width='stretch')


H_COLS = [('engagement_date','Date'),('sermon_title','Sermon'),('scripture','Scripture'),
          ('church_name','Church'),('location','Location'),('service','Service'),
          ('occasion','Occasion'),('status','Status'),('notes','Notes')]
S_COLS = [('title','Title'),('scripture','Scripture'),('topic','Topic'),('series','Series'),('times','Times preached')]
C_COLS = [('name','Church'),('city','City'),('state','State'),('pastor','Pastor'),('times','Times preached'),('last','Last preached')]


def show_history(rows, empty='No matching engagements.'):
    display_rows(rows, H_COLS, empty)


def church_label(c):
    place = ', '.join(filter(None,[c.get('city'),c.get('state')]))
    return c['name'] + (' · ' + place if place else '')


def sermon_label(s):
    return s['title'] + (' · ' + s['scripture'] if s.get('scripture') else '')


def pick(records, label, formatter, key, selected=None, allow_new=False):
    by_id = {r['id']:r for r in records}
    options = ([None] if allow_new else []) + list(by_id)
    if not options:
        return None
    index = options.index(selected) if selected in options else 0
    return st.selectbox(label, options, index=index, key=key,
                        format_func=lambda i: formatter(by_id[i]) if i else 'Add new record')


def input_text(label, old, key, prefix, long=False):
    fn = st.text_area if long else st.text_input
    return fn(label, value=old.get(key) or '', key=prefix+key).strip()


def as_date(v):
    return date.fromisoformat(v) if v else None


def login(api):
    st.title('My Sermon Library')
    st.caption('Your private sermon library and preaching history')
    st.info('Sign in with the email and password you created in Supabase Authentication.')
    with st.form('login', clear_on_submit=True):
        email = st.text_input('Email address')
        password = st.text_input('Password', type='password')
        submitted = st.form_submit_button('Sign in', type='primary', width='stretch')
    if submitted:
        if not email.strip() or not password:
            st.error('Enter your email address and password.')
        else:
            try:
                api.login(email.strip(), password)
                st.rerun()
            except LibraryError:
                st.error('Sign-in failed. Check your email/password and that your Supabase project is active.')
    st.caption('Only your authenticated account can access your library. No public registration.')
    st.stop()


def render_documents(api, sid, docs):
    st.subheader('Manuscripts and documents')
    with st.expander('Attach a file or document link'):
        with st.form('upload_'+sid, clear_on_submit=True):
            f = st.file_uploader('Choose a file (up to 20 MB)', type=['pdf','doc','docx','ppt','pptx','txt','md','rtf','odt','xlsx','xls'])
            kind = st.selectbox('Document type', ['Manuscript','Outline','Presentation','Study notes','Other'])
            notes = st.text_input('Attachment notes (optional)')
            if st.form_submit_button('Upload attachment'):
                if f is None:
                    st.error('Select a document first.')
                elif f.size > MAX_FILE:
                    st.error('File is over the 20 MB limit.')
                else:
                    api.upload(sid, f.name, f.getvalue(), kind, notes)
                    flash('Attachment uploaded.')
        with st.form('external_'+sid, clear_on_submit=True):
            name = st.text_input('Link title')
            url = st.text_input('Document URL (Google Drive, Dropbox, etc.)')
            notes = st.text_input('Link notes')
            if st.form_submit_button('Save document link'):
                if not name.strip() or not safe_link(url.strip()):
                    st.error('Enter a title and valid HTTP or HTTPS link.')
                else:
                    api.save('sermon_documents', {'sermon_id':sid,'document_name':name.strip(),
                             'document_type':'Link','external_url':url.strip(),'notes':notes.strip()})
                    flash('Link saved.')
    existing = [d for d in docs if d['sermon_id']==sid]
    if not existing:
        st.caption('No documents attached to this sermon yet.')
    for d in existing:
        with st.expander(d['document_name']):
            st.caption(d.get('document_type') or 'Document')
            if d.get('notes'):
                st.text(d['notes'])
            if safe_link(d.get('external_url')):
                st.link_button('Open document link', d['external_url'])
            if d.get('storage_path'):
                cachekey = 'file_'+d['id']
                if st.button('Prepare download', key='prepare_'+d['id']):
                    # Retain no other prepared attachment to bound memory consumption.
                    for k in list(st.session_state):
                        if k.startswith('file_'):
                            del st.session_state[k]
                    st.session_state[cachekey] = api.download(d['storage_path'])
                if cachekey in st.session_state:
                    st.download_button('Download document', st.session_state[cachekey],
                                       file_name=d['document_name'], mime='application/octet-stream',
                                       key='download_'+d['id'], on_click='ignore')
            if st.checkbox('Confirm removal of this attachment', key='confirmdoc_'+d['id']):
                if st.button('Remove attachment',key='removedoc_'+d['id']):
                    api.remove_document(d)
                    st.session_state.pop('file_'+d['id'],None)
                    flash('Attachment removed.')


def record_actions(api, records, table, scope, label, detail, blocked=lambda r: False):
    """List first; open a form only when explicitly requested."""
    state = 'active_' + scope
    if st.button('Add new ' + label, key=scope+'_add', type='primary'):
        st.session_state[state] = 'new'
        st.rerun()
    if not records:
        st.info('No matching records.')
    for r in records:
        rid = r['id']
        with st.container(border=True):
            a,b,c = st.columns([5,1,1])
            with a:
                st.text(detail(r))
            if b.button('Edit', key=scope+'_edit_'+rid):
                st.session_state[state] = rid
                st.rerun()
            if c.button('Delete', key=scope+'_delete_'+rid):
                st.session_state['delete_'+scope] = rid
                st.rerun()
            if st.session_state.get('delete_'+scope)==rid:
                if blocked(r):
                    st.warning('This record has linked engagements or documents. Remove those links first to protect your history.')
                else:
                    st.warning('Permanently delete this '+label+'?')
                    if st.button('Confirm deletion',key=scope+'_confirm_'+rid):
                        api.remove(table,rid)
                        st.session_state.pop('delete_'+scope,None)
                        if st.session_state.get(state)==rid:
                            st.session_state.pop(state,None)
                        flash('Record deleted.')
                if st.button('Cancel deletion',key=scope+'_canceldelete_'+rid):
                    st.session_state.pop('delete_'+scope,None)
                    st.rerun()
    active=st.session_state.get(state)
    if active is None:
        return False,None
    if active!='new' and not any(r['id']==active for r in records):
        st.caption('Clear your search to return to the selected record.')
        return False,None
    if st.button('Close form / cancel editing',key=scope+'_close'):
        st.session_state.pop(state,None)
        st.rerun()
    return True,None if active=='new' else active


def render_sermons(api, sermons, history, docs, stats):
    st.header('Sermon Library')
    st.caption('Add each sermon once, then reuse it at as many churches as needed.')
    q = st.text_input('Find a sermon by title, Scripture, topic or series')
    matches = find_matches(sermons,q,['title','scripture','supporting_scriptures','topic','series'])
    if q and not matches:
        st.warning('No matching sermons. Clear the search to view your library.')
    opened,sid = record_actions(api,matches,'sermons','sermons','sermon',
        lambda r: sermon_label(r)+' · '+str(stats['frequency'][r['id']])+' preached',
        lambda r: any(h['sermon_id']==r['id'] for h in history) or any(d['sermon_id']==r['id'] for d in docs))
    if not opened: return
    old = next((s for s in sermons if s['id']==sid),{})
    prefix = 'sform_'+str(sid)+'_'
    with st.form('sermon_'+str(sid),clear_on_submit=not bool(sid)):
        st.subheader('Edit sermon' if sid else 'Add a sermon')
        fields = {}
        for k,label in [('title','Sermon title *'),('scripture','Primary Scripture'),('supporting_scriptures','Supporting Scriptures'),('topic','Topic / category'),('series','Sermon series')]:
            fields[k] = input_text(label,old,k,prefix)
        a,b = st.columns(2)
        with a:
            written = st.date_input('Date written (optional)', value=as_date(old.get('date_written')), min_value=date(1900,1,1),max_value=date(2100,12,31),key=prefix+'written')
        with b:
            duration=st.number_input('Length in minutes (0 = unspecified)',min_value=0,max_value=1440,value=old.get('duration_minutes') or 0,key=prefix+'length')
        fields['date_written']=written.isoformat() if written else None
        fields['duration_minutes']=int(duration) if duration else None
        for k,label in [('description','Summary / big idea'),('outline','Outline'),('manuscript','Full manuscript'),('notes','Private notes')]:
            fields[k] = input_text(label,old,k,prefix,long=True)
        if st.form_submit_button('Save sermon',type='primary'):
            if not fields['title']:
                st.error('Sermon title is required.')
            else:
                saved=api.save('sermons',fields,sid)
                st.session_state['active_sermons']=saved['id']
                flash('Sermon saved. Select it from the library to attach documents.')
    if sid:
        preached=[h for h in history if h['sermon_id']==sid and h['status']=='preached']
        st.metric('Times preached',len(preached))
        st.subheader('Churches and dates this sermon was preached')
        show_history(preached,'No previous preaching records for this sermon.')
        render_documents(api,sid,docs)


def render_churches(api, churches, history):
    st.header('Church Directory')
    q=st.text_input('Find a church by name, location or pastor')
    matches=find_matches(churches,q,['name','city','state','pastor','country'])
    opened,cid=record_actions(api,matches,'churches','churches','church',church_label,
        lambda r: any(h['church_id']==r['id'] for h in history))
    if not opened: return
    old=next((c for c in churches if c['id']==cid),{})
    prefix='cform_'+str(cid)+'_'
    with st.form('church_'+str(cid),clear_on_submit=not bool(cid)):
        st.subheader('Edit church' if cid else 'Add a church')
        fields={}
        for k,label in [('name','Church name *'),('pastor','Pastor'),('address','Street address'),('city','City'),('state','State / province'),('postal_code','ZIP / postal code'),('country','Country'),('email','Email'),('phone','Phone'),('website','Website')]:
            default={**old,'country':old.get('country') or 'United States'}
            fields[k]=input_text(label,default,k,prefix)
        fields['notes']=input_text('Church notes',old,'notes',prefix,long=True)
        if st.form_submit_button('Save church',type='primary'):
            if not fields['name']:
                st.error('Church name is required.')
            else:
                api.save('churches',fields,cid)
                st.session_state['active_churches']=saved['id']
                flash('Church saved.')
    if cid:
        done=[h for h in history if h['church_id']==cid and h['status']=='preached']
        a,b=st.columns(2)
        a.metric('Times preached here',len(done)); b.metric('Distinct sermons',len({h['sermon_id'] for h in done}))
        st.subheader('All sermons preached at this church')
        show_history(done,'No previous preaching records at this church.')
        st.subheader('Upcoming and other engagements')
        show_history([h for h in history if h['church_id']==cid and h['status']!='preached'])


def render_engagements(api, sermons, churches, history, planned=False):
    st.header('Upcoming Engagements' if planned else 'Preaching History')
    options=[h for h in history if not planned or h['status']=='planned']
    if not sermons or not churches:
        st.info('First add at least one sermon and one church in the library and directory.')
        return
    scope='planned' if planned else 'history'
    q=st.text_input('Search engagements',key=scope+'_search')
    options=find_matches(options,q,['engagement_date','sermon_title','church_name','service','occasion','status'])
    opened,eid=record_actions(api,options,'preaching_history',scope,'engagement',
        lambda h: f"{h['engagement_date']} · {h['sermon_title']} · {h['church_name']}\n{h.get('service') or ''} · {h.get('occasion') or 'No occasion'} · {h['status']}")
    if not opened: return
    old=next((h for h in history if h['id']==eid),{})
    prefix='eng_'+str(planned)+'_'+str(eid)+'_'
    # Selectors are deliberately outside a form so the prior warning updates immediately.
    sid=pick(sermons,'Sermon',sermon_label,prefix+'sermon',selected=old.get('sermon_id'))
    cid=pick(churches,'Church',church_label,prefix+'church',selected=old.get('church_id'))
    prior=prior_preachings(history,sid,cid,eid)
    if prior:
        st.warning('You have previously preached this sermon at this church on: '+', '.join(h['engagement_date'] for h in prior))
    else:
        st.success('No previous preaching record for this sermon at this church.')
    with st.form(prefix+'form', clear_on_submit=not bool(eid)):
        day=st.date_input('Speaking date',value=as_date(old.get('engagement_date')) or date.today(),min_value=date(1900,1,1),max_value=date(2100,12,31),key=prefix+'date')
        service=st.text_input('Service (e.g. Sunday AM)',value=old.get('service') or '',key=prefix+'service')
        occasion=st.text_input('Occasion (e.g. missions conference)',value=old.get('occasion') or '',key=prefix+'occasion')
        status_choices=['preached','planned','cancelled']
        status=st.radio('Status',status_choices,index=status_choices.index(old.get('status','planned' if planned else 'preached')),horizontal=True,format_func=str.title,key=prefix+'status')
        notes=st.text_area('Engagement notes',value=old.get('notes') or '',key=prefix+'notes')
        if st.form_submit_button('Save engagement',type='primary'):
            if status=='preached' and day>date.today():
                st.error('A future engagement should be marked Planned.')
            elif status!='cancelled' and any(h['id']!=eid and h['status']!='cancelled' and h['sermon_id']==sid and h['church_id']==cid and h['engagement_date']==day.isoformat() and (h.get('service') or '').strip().casefold()==service.strip().casefold() for h in history):
                st.error('An engagement already exists for this sermon, church, date and service. Edit the existing record instead.')
            else:
                api.save('preaching_history',{'sermon_id':sid,'church_id':cid,'engagement_date':day.isoformat(),'service':service.strip(),'occasion':occasion.strip(),'status':status,'notes':notes.strip()},eid)
                st.session_state.pop('active_'+scope,None)
                flash('Engagement saved.')


def render_dashboard(sermons,churches,history,stats):
    st.header('Dashboard')
    if not sermons and not churches:
        st.info('Welcome to your new library. Use the sidebar to add your first sermon and church, then record your first speaking engagement.')
    cols=st.columns(4)
    for col,label,value in zip(cols,['Sermons','Churches visited','Preached this year','Upcoming'],[stats['sermons'],stats['visited'],stats['this_year'],stats['upcoming']]):
        col.metric(label,value)
    st.caption(f"{stats['churches']} churches in your directory · {stats['preached']} lifetime recorded preaching engagements")
    st.subheader('Recent preaching')
    show_history([h for h in history if h['status']=='preached'][:10])
    st.subheader('Upcoming engagements')
    show_history(sorted([h for h in history if h['status']=='planned' and h['engagement_date']>=date.today().isoformat()],key=lambda h:h['engagement_date'])[:10])
    st.subheader('Most frequently preached sermons')
    freq=sorted([{**s,'times':stats['frequency'][s['id']]} for s in sermons if stats['frequency'][s['id']]],key=lambda s:(-s['times'],s['title'].lower()))
    display_rows(freq[:10],S_COLS,'Preaching statistics will appear once you record sermons as preached.')


def render_search(sermons,churches,history,stats):
    st.header('Search your library')
    mode=st.radio('Search by',['Church','Sermon','Scripture or topic','Everything'],horizontal=True)
    q=st.text_input('Search keywords')
    sm=find_matches(sermons,q,['title','scripture','supporting_scriptures','topic','series','description'])
    cm=find_matches(churches,q,['name','city','state','country','pastor'])
    if mode=='Church':
        cid=pick(cm,'Select a matching church',church_label,'search_church')
        sm=[]
        results=[h for h in history if cid and h['church_id']==cid]
    elif mode in ('Sermon','Scripture or topic'):
        fields=['title','scripture'] if mode=='Sermon' else ['scripture','supporting_scriptures','topic','series']
        sm=find_matches(sermons,q,fields)
        sid=pick(sm,'Select a matching sermon',sermon_label,'search_sermon_'+mode)
        cm=[]
        results=[h for h in history if sid and h['sermon_id']==sid]
    else:
        sids={s['id'] for s in sm}; cids={c['id'] for c in cm}
        results=[h for h in history if h['sermon_id'] in sids or h['church_id'] in cids]
    status=st.radio('Show',['Preached only','All engagements'],horizontal=True)
    if status=='Preached only':
        results=[h for h in results if h['status']=='preached']
    st.subheader(f'{len(results)} matching preaching records')
    show_history(results)
    if results:
        st.download_button('Export these results (CSV)',csv_export(results,HISTORY_CSV),'sermon-search.csv','text/csv',on_click='ignore')
    if mode!='Church':
        st.subheader('Matching sermons')
        display_rows([{**s,'times':stats['frequency'][s['id']]} for s in sm],S_COLS)
    if mode in ('Church','Everything'):
        st.subheader('Matching churches')
        display_rows(cm,C_COLS[:4])


def render_backup(api,records,history):
    st.header('Backup & Export')
    st.write('Save an independent copy of your records. Keep exported files private because they contain your sermons and church contact information.')
    st.download_button('Download preaching history (CSV)',csv_export(history,HISTORY_CSV),'preaching-history.csv','text/csv',on_click='ignore')
    st.download_button('Download sermon index (CSV)',csv_export(records['sermons'],['title','scripture','supporting_scriptures','topic','series','date_written','duration_minutes','description','notes']),'sermons.csv','text/csv',on_click='ignore')
    st.download_button('Download churches (CSV)',csv_export(records['churches'],CHURCH_FIELDS),'churches.csv','text/csv',on_click='ignore')
    st.subheader('Portable backup archive')
    st.caption('Includes all table records as JSON, a history CSV, document links and up to 100 MB of uploaded files. External linked documents are not copied. This is a manual export, not automatic restore or scheduled backup.')
    if st.button('Prepare backup archive',type='primary'):
        with st.spinner('Preparing private archive…'):
            data,missing=make_backup(api,records)
            st.session_state.backup_result=(data,missing)
    if 'backup_result' in st.session_state:
        data,missing=st.session_state.backup_result
        if missing:
            st.warning(f'{len(missing)} uploaded file(s) could not be included or exceeded the backup limit. See manifest.json and download them separately.')
        else:
            st.success('Archive ready.')
        st.download_button('Download backup ZIP',data,f'my-sermon-library-{date.today().isoformat()}.zip','application/zip',on_click='ignore')


def main():
    url,key=setting('SUPABASE_URL'),setting('SUPABASE_KEY')
    if not url or not key:
        st.title('My Sermon Library')
        st.error('Setup required: add SUPABASE_URL and SUPABASE_KEY in Streamlit app secrets. Use the publishable or legacy anon key, never the secret or service_role key.')
        st.stop()
    if 'auth' not in st.session_state:
        st.session_state.auth={}
    api=API(url,key,st.session_state.auth)
    if not api.session.get('access_token'):
        login(api)
    api.ensure_session()
    st.sidebar.title('My Sermon Library')
    st.sidebar.caption(api.session.get('user',{}).get('email','Private account'))
    if st.sidebar.button('Sign out',width='stretch'):
        try:
            api.logout()
        except LibraryError:
            pass
        clear_private_state()
        st.rerun()
    page=st.sidebar.radio('Navigation',PAGES)
    st.sidebar.caption('Version 1.1')
    st.sidebar.caption('All records are stored in your private Supabase account.')
    st.title('My Sermon Library')
    if 'notice' in st.session_state:
        st.success(st.session_state.pop('notice'))
    records={t:api.rows(t) for t in TABLES}
    sermons=sorted(records['sermons'],key=lambda s:s['title'].casefold())
    churches=sorted(records['churches'],key=lambda c:(c['name'].casefold(),c.get('city') or ''))
    history=joined_history(records['preaching_history'],sermons,churches)
    stats=counts(history,sermons,churches)
    if page=='Dashboard': render_dashboard(sermons,churches,history,stats)
    elif page=='Sermon Library': render_sermons(api,sermons,history,records['sermon_documents'],stats)
    elif page=='Church Directory': render_churches(api,churches,history)
    elif page=='Preaching History': render_engagements(api,sermons,churches,history)
    elif page=='Upcoming Engagements': render_engagements(api,sermons,churches,history,True)
    elif page=='Search': render_search(sermons,churches,history,stats)
    elif page=='Backup & Export': render_backup(api,records,history)


try:
    main()
except SessionExpired:
    clear_private_state()
    st.warning('Your session has expired. Sign in again to continue.')
    if st.button('Return to sign in'):
        st.rerun()
except LibraryError as err:
    st.error(str(err))
    st.caption('Check your settings and try again. Do not share your password or private keys.')
    if st.button('Reload application'):
        st.rerun()
