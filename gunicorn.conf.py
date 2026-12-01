
import minorimpact.config

yyreader_config = minorimpact.config.getConfig(script_name = 'yyreader')

wsgi_app = 'yyreader.server:app'
bind = f'0.0.0.0:{yyreader_config['server']['port']}'

if ('access_log_file' in yyreader_config['server'] and yyreader_config['server']['access_log_file']):
    accesslog = yyreader_config['server']['access_log_file']

if ('error_log_file' in yyreader_config['server'] and yyreader_config['server']['error_log_file']):
    errorlog = yyreader_config['server']['error_log_file']

if (eval(yyreader_config['server']['debug'])):
    loglevel = "DEBUG"

if ('threads' in yyreader_config['server']):
    threads = yyreader_config['server']['threads']

# set to true to force gunicorn to auto reload files during development
reload = True
