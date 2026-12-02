#!/usr/bin/env python3

from datetime import datetime,timedelta
from dumper import dump
from flask import current_app, Flask, g, make_response, render_template, redirect, request, Response
import minorimpact.config
import base64
import os
import pickle
import re
import rsa
import sqlite3
import urllib.parse
from . import comic, backend

comic_cache = {}
publicKey, privateKey = rsa.newkeys(512)

app = Flask(__name__, template_folder='templates')

def main():
    config = minorimpact.config.getConfig(script_name = 'yyreader')

    debug = False
    if ('debug' in config['server']):
        config_debug = eval(config['server']['debug'])
        if (config_debug is True):
            debug = True

    #db = get_db()
    #backend.init_db(db = db)

    app.config.update(
        #EXPLAIN_TEMPLATE_LOADING=True,
        #SECRET_KEY='dev',
        #DATABASE=config['default']['db'],
    )

    app.run(port = config['server']['port'], host = '0.0.0.0', debug = debug)

#@app.errorhandler(Exception)
#def bad_request(e):
#    print(e)
#    return ("bad request", 400)
#app.register_error_handler(400, bad_request)

@app.before_request
def before_request():
    config = get_config()

    if ('allowed_ips' in g and request.remote_addr not in g.allowed_ips):
        return ("Permission denied", 403)

    authorized = request.cookies.get('authorized')
    decrypted = None
    if (authorized is not None and authorized != ''):
        try:
            decoded = base64.urlsafe_b64decode(authorized.encode())
            decrypted = rsa.decrypt(decoded, privateKey).decode()
        except Exception as e:
            #print("authorization token decription failed")
            pass

    if (request.path != '/login' and 'password' in config['server'] and config['server']['password'] is not None and decrypted != config['server']['password'] ):
        return redirect('/login')

    clean_cache()

def clean_cache():
    ids = [key for key in comic_cache]
    for id in ids:
        if (('date' in comic_cache[id] and datetime.now() > comic_cache[id]['date'] + timedelta(hours=2)) or ('date' not in comic_cache[id])):
           del comic_cache[id]


def complementaryColor(my_hex):
    """Returns complementary RGB color

    Example:
    >>>complementaryColor('FFFFFF')
    '000000'
    """
    if my_hex[0] == '#':
        my_hex = my_hex[1:]
    rgb = (my_hex[0:2], my_hex[2:4], my_hex[4:6])
    comp = ['%02X' % (255 - int(a, 16)) for a in rgb]
    return ''.join(comp)

def get_comic_dir():
    if ('comic_dir' not in g):
        comic_dir = g.config['default']['comic_dir']
        comic_dir = re.sub(r'/$', '', comic_dir)
        g.comic_dir = comic_dir

    return g.comic_dir

def get_db():
    if ('db' not in g):
        g.db = backend.connect()

    return g.db

def get_config():
    if ('config' not in g):
        g.config =  minorimpact.config.getConfig(script_name = 'yyreader')
        g.allowed_ips = []
        if ('allow_ip' in g.config['server']):
             g.allowed_ips = g.config['server']['allow_ip'].split(',')

    return g.config

def get_filter(filter = None):
    cookie_filter = request.cookies.get('filter')
    if (cookie_filter):
        f = pickle.loads(base64.urlsafe_b64decode(cookie_filter))
        if (f is None):
            return None
        if (filter in f):
            return f[filter]
        return f
    return None

def get_home_link(year = None, month = None):
    # I can't decide if going back to the latest beacon or going back to the last date viewed is a better definition of 'home'
    db = get_db()
    beacons = backend.get_beacons(db = db)
    traversal = request.cookies.get('traversal')
    #if (len(beacons) > 0):
    #    if ( year is not None and month is not None and beacons[0]['name'] == f'{year}/{month}'):
    #        # TODO: Figure out why this is here and why it returns 'None' rather than a link to this
    #        #   year and month.
    #        return None
    #    # TODO: Just change everything on the frontend over to 'year/month' so I can stop all these stupid translations.
    #    return { 'url':'/dates/' + beacons[0]['name'], 'text': "{}/{}".format(beacons[0]['name'].split('/')[1], beacons[0]['name'].split('/')[0]) }
    if (traversal == 'series'):
        if (request.cookies.get('series')):
            traversal_series = request.cookies.get('series')
            return {'url':traversal_series.split('|')[0], 'text':traversal_series.split('|')[1]}
        else:
            return {'url':'/seriess', 'text':'Series'}
    elif (traversal == 'current'):
        return {'url':'/current', 'text':'Current'}
    else: # traversal == 'date'
        if (request.cookies.get('date')):
            traversal_date = request.cookies.get('date')
            return {'url':traversal_date.split('|')[0], 'text':traversal_date.split('|')[1]}
        else:
            return {'url':'dates', 'text':'Dates'}


    year = backend.get_years(db = db)[0]
    month = backend.get_months(year, db = db)[0]
    home = '{}/{}'.format(year, month)
    backend.add_beacon(home, db = db)
    return {'url':'/dates/' + home, 'text':'{}/{}'.format(month, year) }

@app.route('/arc/<arc>')
def arc(arc = None):
    db = get_db()
    home = get_home_link()
    cursor = db.cursor()
    comics = []
    #TODO: backend.get_comics_data_by_arc()
    #TODO: Fix navigation.
    for row in cursor.execute('select id, storyArc, comicInfoId from comic_info_arc where storyArc=?', (arc,)).fetchall():
        comics.append({ 'yacreader':backend.get_comic_data_by_id(row['comicInfoId'], db = db) })

    nav = { 'home':home }
    return render_template('comics.html',  items = comics, nav = nav)

@app.route('/arclink')
@app.route('/arclink/<int:aft_id>')
@app.route('/arclink/<int:aft_id>/<int:fore_id>')
def arclink(aft_id = None, fore_id = None):
    home = get_home_link()
    db = get_db()
    cursor = db.cursor()
    comic_dir = get_comic_dir()

    if (aft_id is not None):
        if (fore_id is not None):
            backend.link(fore_id, aft_id, db = db)
        else:
            cursor.execute('insert into arclinkskip(comicInfoId) values (?)', (aft_id,))
            db.commit()
        return redirect('/arclink')

    for row in cursor.execute('select id, storyArc, comicInfoId from comic_info_arc').fetchall():
        storyArc = row['storyArc']
        arclinkskip = cursor.execute('select id from arclinkskip where comicInfoId=?', (row['comicInfoId'],)).fetchone()
        if (arclinkskip is not None):
            continue

        arc_issue = backend.get_comic_data_by_id(row['comicInfoId'], db = db)
        if (arc_issue['fore_id'] is not None):
            continue
        previous_issue = None

        i = 0
        comics = backend.get_comics_data_by_series(arc_issue['series'], db = db)
        for i in range(0, len(comics)):
            if (arc_issue['id'] == comics[i]['id'] and i > 0):
                row = cursor.execute('select id, storyArc, comicInfoId from comic_info_arc where comicInfoId=?', (comics[i-1]['id'],)).fetchone()
                if (row is not None and row['storyArc'] == storyArc):
                    previous_issue = comics[i-1]
                break
        if (previous_issue is not None):
            break

    c1 = comic.comic(comic_dir + '/' + arc_issue['path'])
    c2 = comic.comic(comic_dir + '/' + previous_issue['path'])

    nav = { 'home':home }
    return render_template('arclink.html',  story_arc = storyArc, issue = arc_issue, issue_page_count = c1.page_count(),  previous_issue = previous_issue, previous_issue_page_count = c2.page_count(), nav = nav)

@app.route('/arcs')
def arcs():
    db = get_db()
    cursor = db.cursor()
    arcs = []
    #TODO: Add an index.
    #TODO: Fix navigation.
    for row in cursor.execute('select distinct(storyArc) as arc from comic_info_arc order by arc').fetchall():
        arcs.append({ 'url':'/arc/{}'.format(urllib.parse.quote(row['arc'])), 'text':row['arc'] })

    nav = { 'home':True }
    return render_template('arcs.html',  items = arcs, nav = nav)

@app.route('/beacons')
def beacons():
    db = get_db()
    beacons = backend.get_beacons(db = db)
    return render_template('beacons.html', beacons = beacons, nav = { 'home':True })

@app.route('/current')
def current():
    items = []
    up = None
    back = None
    forth = None
    home = None
    db = get_db()

    #for y in backend.get_comics_data_by_date(1986, 1):
    for y in backend.get_comics_data_by_current(db = db):
        short_series = '{} ({})'.format(y['series'][0:25], y['series'])
        items.append({ 'yacreader': y, 'date':y['date'].strftime('%m/%d/%Y'), 'short_series':short_series, 'datelink':'/dates/{}'.format(y['date'].strftime('%Y/%m')) })

    nav = {'back':back, 'forth':forth, 'up':up, 'home':home }
    response = make_response(render_template('comics.html', items = items, nav = nav ))
    response.set_cookie('traversal', 'current', max_age=60*60*24*365)
    return response

@app.route('/dates')
@app.route('/dates/<int:year>')
@app.route('/dates/<int:year>/<int:month>')
def dates(year = None, month = None):
    items = []
    up = None
    back = None
    forth = None
    #home = get_home_link(year, month)
    home = None
    db = get_db()

    if (year is None and month is None):
        for year in backend.get_years(db = db):
            items.append({ 'url':'/dates/{}'.format(year), 'text':'{}'.format(year) })
        nav = { 'back':back, 'up':up, 'forth':forth, 'home':home }
        return render_template('byyear.html', items = items, nav = nav)

    elif (year is not None and month is None):
        years = backend.get_years(db = db)
        i = 0
        while i < len(years):
            if (years[i] == year):
                if (i > 0): back = { 'url': '/dates/{}'.format(years[i-1]), 'text':'{}'.format(years[i-1]) }
                if (i < len(years)-1): forth = { 'url': '/dates/{}'.format(years[i+1]), 'text':'{}'.format(years[i+1]) }
                break
            i = i + 1
        for month in backend.get_months(year, db = db):
            items.append({ 'url':'/dates/{}/{}'.format(year, month), 'text':'{}/{}'.format(month, year) })

        up = { 'url':'/dates', 'text':'Years' }
        nav = { 'back':back, 'forth':forth, 'up': up,'home':home }
        return render_template('bymonth.html', items = items, nav = nav)

    elif (year is not None and month is not None):
        backend.update_beacon('{}/{}'.format(year, month), db = db)

        up = { 'url':'/dates/{}'.format(year), 'text':str(year) }
        (prev_year, prev_month) = backend.get_previous_date(year, month, db = db)
        if (prev_year is not None):
            back = { 'url':'/dates/{}/{}'.format(prev_year, prev_month), 'text':'{}/{}'.format(prev_month, prev_year) }
            if (backend.get_beacon('{}/{}'.format(prev_year, prev_month), db = db) is not None):
                backend.delete_beacon('{}/{}'.format(prev_year, prev_month), db = db)
                backend.add_beacon('{}/{}'.format(year, month), db = db)

        (next_year, next_month) = backend.get_next_date(year, month, db = db)
        if (next_year is not None):
            forth = { 'url':'/dates/{}/{}'.format(next_year, next_month), 'text':'{}/{}'.format(next_month, next_year) }

        for y in backend.get_comics_data_by_date(year, month, db = db):
            short_series = '{} ({})'.format(y['series'][0:25], y['series'])
            items.append({ 'yacreader': y, 'date':y['date'].strftime('%m/%d/%Y'), 'short_series':short_series, 'datelink':'/dates/{}'.format(y['date'].strftime('%Y/%m')) })

        ##if (backend.get_beacon('{}/{}'.format(year, month)) is None):
        ##    beacon = {'url':'/drop/{}/{}'.format(year, month), 'text':'Drop Beacon'}
        #if (len(backend.get_beacons()) > 1):
        #    beacon = {'url':'/take/{}/{}'.format(year, month), 'text':'Take Beacon'}
        #else:
        #    beacon = {'url':'/drop/{}/{}'.format(year, month), 'text':'Drop Beacon'}
        nav = {'back':back, 'forth':forth, 'up':up, 'home':home }
        response = make_response(render_template('comics.html', items = items, nav = nav ))
        response.set_cookie('traversal', 'date', max_age=60*60*24*365)
        response.set_cookie('date', '/dates/{}/{}|{}/{}'.format(year, month, month, year), max_age=60*60*24*365)
        return response

@app.route('/cover/<int:id>')
@app.route('/cover/<int:id>/<hash>')
def cover(id, hash = None):
    cover_file = None

    # If we include the hash, it will read the cached cover file directly and doesn't need a database connection. If it can't do that it will establish
    #   it's own connection and do what it needs to do.
    # TODO: I know there's an issue where the hash in the database no longer matches the actual file, and in that case this will generate a new
    #   cover every time. I don't know what to do about that.
    cover_data = backend.get_cover(id, hash = hash)

    if (cover_data is not None):
        return Response(cover_data, mimetype = 'image/jpeg')

@app.route('/drop/<int:year>/<int:month>')
def drop(year, month):
    db = get_db()
    beacon = '{}/{}'.format(year, month)
    backend.add_beacon(beacon, db = db)
    return redirect('/dates/' + beacon)

@app.route('/filter')
def filter():
    filter = {'publishers':[], 'labels':[]}
    cookie_filter = request.cookies.get('filter')
    if (cookie_filter):
        filter = get_filter()
        if (filter is not None):
            if ('publishers' not in filter):
                filter['publishers'] = []
            if ('labels' not in filter):
                filter['labels'] = []

    if (len(request.args) > 0):
        filter = {'publishers':[], 'labels':[]}
        for arg in request.args:
            m = re.search('^p_(.+)$', arg)
            if (m):
                publisher = m.group(1)
                if (request.args.get(arg) == 'on' and publisher not in filter['publishers']):
                    filter['publishers'].append(publisher)
            m = re.search('^l_(.+)$', arg)
            if (m):
                label = m.group(1)
                if (request.args.get(arg) == 'on' and label not in filter['labels']):
                    filter['labels'].append(label)

        #print(filter)
        pickled = str(base64.urlsafe_b64encode(pickle.dumps(filter)), 'utf-8')
        traversal = request.cookies.get('traversal') if request.cookies.get('traversal') else 'date'
        home = get_home_link()
        #dump(home)
        response = make_response(redirect(home['url']))

        response.set_cookie('filter', pickled)
        return response

    publishers = []
    for publisher in backend.get_publishers():
        publishers.append(publisher)

    labels = []
    for label in backend.get_labels():
        labels.append(label)

    home = get_home_link()
    #dump(home)
    nav = {'home':home }
    response = make_response(render_template('filter.html', filter = filter, publishers = publishers, labels = labels, nav = nav))
    return response

@app.route('/history')
@app.route('/history/<int:page>')
def history(page = 1):
    per_page = 50
    back = None
    index = []
    up = { 'url':'/', 'text':'Index' }
    forth = None
    items = []
    home = get_home_link()

    db = get_db()

    history = backend.get_history(db = db)

    (page_count, spillover) = divmod(len(history), per_page)
    if (spillover > 0): page_count = page_count + 1
    if (page < 1): page = 1
    if (page > page_count): page = page_count

    if (page_count > 1):
        for p in range(1,page_count+1):
            if (p == page):
                index.append({'text':str(p) })
            else:
                index.append({'url':'/history/{}'.format(p), 'text':str(p) })

    for y in history[((page-1)*per_page):(page*per_page)]:
        items.append({ 'yacreader': y, 'date':y['date'].strftime('%m/%d/%Y'), 'datelink':'/dates/{}'.format(y['date'].strftime('%Y/%m')) })
    nav = { 'up':None, 'back':None, 'forth':None, 'home':home }
    response = Response(render_template('history.html',  items = items, nav = nav, index = index))
    return response

@app.route('/')
@app.route('/home')
def home():
    return redirect(get_home_link()['url'])

@app.route('/label/<int:id>')
def label(id):
    labels = []
    if (len(request.args) > 0):
        for arg in request.args:
            m = re.search('^l_(.+)$', arg)
            if (m):
                label = m.group(1)
                if (request.args.get(arg) == 'on' and label not in labels):
                    labels.append(label)
    backend.set_labels(id, labels)
    return redirect('/read/{}'.format(id))

@app.route('/login', methods = ['GET', 'POST'])
def login():
    config = get_config()
    response = Response(render_template('login.html'))
    if request.method == 'POST':
        if (request.form['password'] == config['server']['password']):
            response = redirect('/home')
            encrypted = rsa.encrypt(config['server']['password'].encode(), publicKey)
            encoded = base64.urlsafe_b64encode(encrypted).decode()
            response.set_cookie('authorized', encoded)
    return response

@app.route('/update/<int:id>')
def update(id):
    db = get_db()
    y = backend.get_comic_data_by_id(id, db = db)
    nav = { 'home':get_home_link() }
    return render_template('update.html', yacreader = y, nav = nav, labels = backend.get_labels())

@app.route('/link/<int:aft_id>')
@app.route('/link/<int:aft_id>/<int:fore_id>')
def link(aft_id, fore_id = None):
    db = get_db()
    y = backend.get_comic_data_by_id(aft_id, db = db)
    if (y['fore_id'] is not None):
        backend.unlink(aft_id)
    else:
        if (fore_id is None):
            # Get the previous series
            issues = backend.get_comics_data_by_series(y['series'], db = db)
            i = 0
            while (i < len(issues)):
                if (issues[i]['issue'] == y['issue'] and (i > 0)):
                    fore_id = issues[i-1]['id']
                    break
                i = i + 1

        if (fore_id is not None):
            backend.link(fore_id, aft_id)

    response = make_response(redirect('/read/{}'.format(aft_id)))
    return response

@app.route('/markunread/<int:id>')
def markunread(id):
    db = get_db()
    backend.mark_unread(id, db = db)
    home = get_home_link()
    response = make_response(redirect(home['url']))
    return response

@app.route('/quit/<series>')
def quit(series):
    db = get_db()
    backend.quit_series(series, db = db)
    home = get_home_link()
    response = make_response(redirect(home['url']))
    return response

@app.route('/read/<int:id>')
@app.route('/read/<int:id>/<int:page>')
#@app.route('/read/<int:id>/<int:page>/<int:zoom>')
#@app.route('/read/<int:id>/<int:page>/<int:zoom>/<int:section>')
#def read(id, page = None, zoom = 1, section = 1):
def read(id, page = None):
    linked = False
    comic_dir = get_comic_dir()
    db = get_db()

    zoom = int(request.args.get('zoom')) if 'zoom' in request.args else 1 
    section = int(request.args.get('section')) if 'section' in request.args else 1 

    # TODO: Experiment with removing the cache.  Up to this point there's been very little need to optimize, and since I started
    #   reading the image data directly from the file without unpacking it first it could be argued that caching as whole is
    #   largely unecessary (I only started caching the 'comic.py' object in the first place so the temp directory didn't get obliterated
    #   every time the object was destroyed, necessitating a lengthy decompression on every read.)
    # This isn't in the cache because subsequent views won't refect the currentPage values.
    #y = backend.get_comic_data_by_id(id)
    #if (id in comic_cache):
    #    #yacreader = comic_cache[id]['yacreader']
    #    c = comic_cache[id]['comic']
    #else:
    #    c = comic.comic(comic_dir + '/' + y['path'])
    #    comic_cache[id] = {}
    #    comic_cache[id]['yacreader'] = y
    #    comic_cache[id]['cover'] = backend.get_cover_file(id, hash = y['hash'])
    #    comic_cache[id]['comic'] = c
    #    comic_cache[id]['date'] = datetime.now()

    y = backend.get_comic_data_by_id(id, db = db)
    c = comic.comic(comic_dir + '/' + y['path'])

    if (page is None):
        page = 1
        if ('current_page' in y and y['current_page'] is not None and y['current_page'] < c.page_count()):
            page = int(y['current_page'])

    if (page > c.page_count()): page = c.page_count()
    if (page < 1): page = 1

    crop = parse_settings_cookie(request.cookies.get('settings'), 'crop') if request.cookies.get('settings') else True
    if (request.args.get('crop','')):
        crop = False if (request.args.get('crop','') == 'False') else True

    #print(f"page:{page}")
    #(w, h) = c.page_size(page, crop = crop)
    #image_height = h
    #image_width = w
    #if (image_height < image_width and half is None):
    #    half = 1

    color = c.page_color(page, crop = crop)
    text_color = '#' + complementaryColor(color)

    forth = None
    back = None
    next_page_url = None
    previous_page_url = None
    up = { 'url':'/series/{}#{}'.format(urllib.parse.quote(f"{y['series']} ({y['volume']})"), y['id']), 'text':'{} #{}'.format(y['series'], y['issue']) }

    traversal = request.cookies.get('traversal') if request.cookies.get('traversal') else 'date'
    traversal_date = '/dates/{}#{}|{}'.format(y['date'].strftime('%Y/%-m'), id, y['date'].strftime('%d/%Y'))
    if (request.cookies.get('date')):
        traversal_date = request.cookies.get('date')
        # Tack on the id of the first book we look at to the last date we visited, so we can always snap back to this point.
        if (re.search(r'^/dates/\d+/\d+#\d+\|', traversal_date) is None):
            traversal_date = traversal_date.split('|')[0] + '#{}'.format(id) + '|' + traversal_date.split('|')[1]

    home = {'url':traversal_date.split('|')[0], 'text':traversal_date.split('|')[1]}
    if (traversal == 'current'):
        home = {'url':'/current', 'text':'Currently Reading'}
    if (traversal == 'series'):
        # If the user was looking specifically at the issues in a particular series, then the page turns on the first and last pages will go the prev/next issues.
        issues = backend.get_comics_data_by_series(y['series'], db = db)
        i = 0
        while (i < len(issues)):
            if (issues[i]['issue'] == y['issue'] and (i > 0) and back is None):
                p = issues[i-1]
                back = {'url': '/read/{}'.format(p['id']), 'text': '#{}'.format(p['issue']) }
                if (p['aft_id'] == y['id']):
                    linked = True
            if (issues[i]['issue'] == y['issue'] and (i < (len(issues) - 1)) and forth is None):
                forth = {'url': '/read/{}'.format(issues[i+1]['id']), 'text': '#{}'.format(issues[i+1]['issue']) }
            if (back is not None and forth is not None):
                break
            i = i + 1
        if (back is None):
            back = {'url': '/series/{}#{}'.format(urllib.parse.quote(f"{y['series']} ({y['volume']})"), id), 'text': '{}'.format(y['series']) }
        if (forth is None):
            forth = {'url': '/series/{}#{}'.format(urllib.parse.quote(f"{y['series']} ({y['volume']})"), id), 'text': '{}'.format(y['series']) }
    elif (traversal == 'date'):
        #back = {'url':traversal_date.split('|')[0], 'text':traversal_date.split('|')[1]}
        #forth = back
        p = backend.get_previous_comic(y['id'], db = db)
        n = backend.get_next_comic(y['id'], db = db)
        #TODO: Figure out how to display long ass titles in what are supposed to be small buttons.  Just the first few
        #   characters?  Maybe tiny cover thumbnails?
        if (p and p['aft_id'] == y['id']):
            linked = True
        if (p):
            back = {'url': '/read/{}'.format(p['id']), 'text':'{} #{}'.format(p['series'], p['issue'])}
        if (n):
            forth = {'url': '/read/{}'.format(n['id']), 'text':'{} #{}'.format(n['series'], n['issue'])}
    elif (traversal == 'current'):
        #back = {'url':traversal_date.split('|')[0], 'text':traversal_date.split('|')[1]}
        #forth = back
        p = backend.get_previous_comic(y['id'], traversal = 'current', db = db)
        n = backend.get_next_comic(y['id'], traversal = 'current', db = db)
        #TODO: Figure out how to display long ass titles in what are supposed to be small buttons.  Just the first few
        #   characters?  Maybe tiny cover thumbnails?
        if (p and p['aft_id'] == y['id']):
            linked = True
        if (p):
            back = {'url': '/read/{}'.format(p['id']), 'text':'{} #{}'.format(p['series'], p['issue'])}
        if (n):
            forth = {'url': '/read/{}'.format(n['id']), 'text':'{} #{}'.format(n['series'], n['issue'])}
    else:
        print("unknown traversal:", traversal)

    if (page == 1 and section == 1 and back):
        previous_page_url =  back['url']
    elif (section > 1):
        previous_page_url = '/read/{}/{}?zoom={}&section={}'.format(id, (page), zoom, section-1)
    elif (zoom > 1 and section == 1):
        previous_page_url = '/read/{}/{}?zoom={}&section={}'.format(id, (page-1), zoom, zoom)
    else:
        previous_page_url = '/read/{}/{}?zoom={}'.format(id, (page-1), zoom)


    if (zoom > 1 and section < zoom):
        next_page_url = '/read/{}/{}?zoom={}&section={}'.format(id, (page), zoom, section + 1)
    elif (page < c.page_count()):
        if (zoom == section or zoom == 1):
            next_page_url = '/read/{}/{}?zoom={}'.format(id, (page+1), zoom)
    elif (page == c.page_count() and forth is not None):
        next_page_url =  forth['url']

    if (parse_settings_cookie(request.cookies.get('settings'), 'logging') is True):
        # TODO: This doesn't get set until you go into settings and turn logging off and on again.
        backend.update_read_log(id, page, page_count = c.page_count(), db = db)

    nav = { 'back':back, 'up': up, 'forth':forth, 'home':home, 'unfixed':True }
    response = make_response(render_template('read.html', zoom = zoom, section = section, page = page, yacreader = y, crop = crop, next_page_url = next_page_url, previous_page_url = previous_page_url, page_count = c.page_count(), nav = nav, data_dir = c.data_dir, background_color = color, text_color = text_color, traversal = traversal, linked = linked ))
    response.set_cookie('series', '/series/{}|{}'.format(urllib.parse.quote(f"{y['series']} ({y['volume']})"), y['series']), max_age=60*60*24*365)
    response.set_cookie('date', traversal_date, max_age=60*60*24*365)
    return response

@app.route('/page/<int:id>/<int:page>')
def page(id, page):
    y = None
    comic_dir = get_comic_dir()
    config = get_config()
    db = get_db()

    zoom = int(request.args.get('zoom')) if 'zoom' in request.args else 1 
    section = int(request.args.get('section')) if 'section' in request.args else 1 

    #if (id in comic_cache):
    #    y = comic_cache[id]['yacreader']
    #    c = comic_cache[id]['comic']
    #else:
    #    y = backend.get_comic_data_by_id(id)
    #    c = comic.comic('/Volumes/Media/Comics/' + y['path'])
    #    comic_cache[id] = {}
    #    comic_cache[id]['yacreader'] = y
    #    comic_cache[id]['comic'] = c
    #    comic_cache[id]['cover'] = backend.get_cover_file(id, hash = y['hash'])
    #    comic_cache[id]['date'] = datetime.now()

    y = backend.get_comic_data_by_id(id, db = db)
    c = comic.comic(f"{config['default']['comic_dir']}/{y['path']}", server = True)

    if (page < 0): page = 1
    if (page > c.page_count()): page = c.page_count()

    crop = True if (request.args.get('crop','True') == 'True') else False
    #zoom = int(request.args.get('zoom', 1))
    #section = int(request.args.get('section', 1))
    #start = datetime.now()
    page_data = c.page(page, crop = crop, zoom = zoom, section = section)
    #print("page:", (datetime.now() - start).total_seconds())
    return Response(page_data, mimetype = 'image/jpeg')

@app.route('/settings')
@app.route('/settings/<setting>/<value>')
@app.route('/settings/<setting>/<value>/<int:id>')
def settings(setting = None, value = None, id = None):
    settings = parse_settings_cookie(request.cookies.get('settings'))

    if ('crop' not in settings): settings['crop'] = True
    if ('logging' not in settings): settings['logging'] = True

    if (setting == 'crop'):
        if (id is not None):
            settings['crop'] = True if (settings['crop'] is False) else False
        else:
            settings['crop'] = True if (value == 'True') else False

    if (setting == 'logging'):
        if (id is not None):
            settings['logging'] = True if (settings['logging'] is False) else False
        else:
            settings['logging'] = False if (value == 'False') else True

    if (id is not None):
        response = make_response(redirect('/read/{}'.format(id)))
    else:
        home = get_home_link()
        nav = nav = {'home':home }
        response = make_response(render_template('settings.html', settings = settings, nav = nav))

    pickled = str(base64.urlsafe_b64encode(pickle.dumps(settings)), 'utf-8')
    response.set_cookie('settings', pickled)
    return response

def parse_settings_cookie(cookie_settings, setting = None):
    settings = {'crop':True, 'logging':True}
    if (cookie_settings):
        #dump(cookie_settings)
        s = pickle.loads(base64.urlsafe_b64decode(cookie_settings))
        if (s is not None):
            settings = s

    if (setting is None):
        #dump(settings)
        return settings
    if (setting in settings):
        return settings[setting]
    return None

@app.route('/series/<series>')
def series(series = None):
    items = []
    up = None
    home = get_home_link()
    db = get_db()

    filter = get_filter()

    series = urllib.parse.unquote(series)
    for y in backend.get_comics_data_by_series(series, filter = filter, db = db):
        items.append({ 'yacreader': y, 'date':y['date'].strftime('%m/%d/%Y'), 'datelink':'/dates/{}#{}'.format(y['date'].strftime('%Y/%m'), y['id']) })

    traversal_method = request.cookies.get('traversal')
    if (traversal_method == 'date'):
        traversal_date = request.cookies.get('date')
        if (traversal_date):
            home = {'url':traversal_date.split('|')[0], 'text':traversal_date.split('|')[1]}
    up = { 'url':'/seriess', 'text':'Series' }
    nav = { 'up':up, 'home':home }
    response = make_response(render_template('comics.html', items = items, nav = nav))
    response.set_cookie('traversal', 'series', max_age=60*60*24*365)
    response.set_cookie('series', '/series/{}|{}'.format(urllib.parse.quote(series), series), max_age=60*60*24*365)
    return response

@app.route('/seriess')
def seriess():
    items = []
    up = None
    home = None
    db = get_db()

    filter = get_filter()

    last = None
    index = []
    for series in backend.get_seriess(filter = filter, db = db):
        if (series[0:1] != last):
            last = series[0:1]
            items.append({ 'name':last })
            index.append({ 'url':'#{}'.format(last), 'text':last })

        items.append({ 'url':'/series/{}'.format(urllib.parse.quote(series)), 'text':series, 'name':None })
    nav = {'up':up, 'home':home }
    return render_template('seriess.html', items = items, nav = nav, index = index)

@app.route('/take/<int:year>/<int:month>')
def take(year, month):
    beacon = '{}/{}'.format(year, month)
    backend.delete_beacon(beacon)
    return redirect('/dates/' + beacon)


@app.teardown_request
def teardown_request(Exception = None):
    if ('db' in g):
        g.db.close()


@app.route('/traverse/<method>/<int:id>')
def traverse(method, id):
    response = make_response(redirect('/read/{}'.format(id)))
    if (method =='series'):
        response.set_cookie('traversal', 'series', max_age=60*60*24*365)
    else:
        response.set_cookie('traversal', 'date', max_age=60*60*24*365)
    return response

