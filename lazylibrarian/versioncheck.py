#  This file is part of Lazylibrarian.
#  Lazylibrarian is free software':'you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#  Lazylibrarian is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#  You should have received a copy of the GNU General Public License
#  along with Lazylibrarian.  If not, see <http://www.gnu.org/licenses/>.

import contextlib
import datetime
import logging
import os
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from shutil import move, rmtree
from urllib.parse import quote

from curl_cffi import requests

import lazylibrarian
from lazylibrarian import database, version, whatsnew
from lazylibrarian.common import dbbackup, docker, proxy_list
from lazylibrarian.config2 import CONFIG
from lazylibrarian.filesystem import DIRS, listdir, path_isdir, syspath
from lazylibrarian.formatter import make_unicode, thread_name
from lazylibrarian.telemetry import TELEMETRY


def run_git(args):
    logger = logging.getLogger(__name__)
    # Function to execute GIT commands taking care of error logging etc
    if CONFIG['GIT_PROGRAM']:
        git_locations = [f"\"{CONFIG['GIT_PROGRAM']}\""]
    else:
        git_locations = ['git']

    if platform.system().lower() == 'darwin':
        git_locations.append('/usr/local/git/bin/git')

    output = None
    err = None

    for cur_git in git_locations:

        cmd = f"{cur_git} {args}"

        cmd = make_unicode(cmd)
        try:
            logger.debug(f'Execute: "{cmd}" with shell in {DIRS.PROG_DIR}')
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 shell=True, cwd=DIRS.PROG_DIR)
            output, err = p.communicate()
            output = make_unicode(output).strip('\n')

            logger.debug(f'Git output: [{output}]')
            if err:
                err = make_unicode(err)
                logger.debug(f'Git err: [{err}]')
            elif not output:
                output = ' '

        except OSError:
            logger.debug(f"Command {cmd} didn't work, couldn't find git")
            continue

        if 'not found' in output or "not recognized as an internal or external command" in output:
            logger.debug(f"Unable to find git with command {cmd}")
            logger.error('git not found - please ensure git executable is in your PATH')
            output = None
        elif 'fatal:' in output or err:
            logger.error('Git returned bad info. Are you sure this is a git installation?')
            output = None
        elif output:
            break

    return output, err


#
# function to determine what type of install we are on & sets current Branch value
# - windows
# - git based
# - deployed source code


def get_install_type():
    # need a way of detecting if we are running a windows .exe file
    # (which we can't upgrade)  rather than just running git or source on windows
    # We use a string in the version.py file for this
    # FUTURE:   Add a version number string in this file too?
    logger = logging.getLogger(__name__)
    CONFIG.set_str('INSTALL_TYPE', '')
    try:
        install = version.LAZYLIBRARIAN_VERSION.lower()
    except AttributeError:
        install = 'unknown'

    if install in ['windows', 'win32build']:
        CONFIG.set_str('INSTALL_TYPE', 'win')
        lazylibrarian.CURRENT_BRANCH = 'Windows'

    elif install == 'package':  # deb, rpm, other non-upgradeable
        CONFIG.set_str('INSTALL_TYPE', 'package')
        CONFIG.set_str('GIT_BRANCH', 'master')

    elif path_isdir(os.path.join(DIRS.PROG_DIR, '.git')):
        CONFIG.set_str('INSTALL_TYPE', 'git')
        CONFIG.set_str('GIT_BRANCH', get_current_git_branch())
    else:
        CONFIG.set_str('INSTALL_TYPE', 'source')
        CONFIG.set_str('GIT_BRANCH', 'master')

    if docker() or install == 'docker':
        CONFIG.set_str('INSTALL_TYPE', f"{CONFIG['INSTALL_TYPE']} DOCKER")

    logger.debug(f"{CONFIG['INSTALL_TYPE']} install detected. Setting Branch to [{CONFIG['GIT_BRANCH']}]")


def get_current_version() -> str:
    # Establish the version of the installed app for Source or GIT only
    # Global variable set in LazyLibrarian.py on startup as it should be
    logger = logging.getLogger(__name__)
    if 'win' in CONFIG['INSTALL_TYPE']:
        logger.debug('Windows install - no update available')

        # Don't have a way to update exe yet, but don't want to set VERSION to None
        version_string = 'Windows Install'

    elif 'git' in CONFIG['INSTALL_TYPE']:
        output, _ = run_git('rev-parse HEAD')

        if not output:
            logger.error('Couldn\'t find latest git installed version.')
            cur_commit_hash = 'GIT HEAD cannot establish version'
        else:
            cur_commit_hash = output.strip()

            # noinspection PyTypeChecker
            if not re.match('^[a-z0-9]+$', cur_commit_hash):
                logger.error('Output doesn\'t look like a hash, not using it')
                cur_commit_hash = 'No Hash found'

        version_string = cur_commit_hash

    elif 'source' in CONFIG['INSTALL_TYPE']:
        version_file = os.path.join(DIRS.CACHEDIR, 'version.txt')
        if not version_file.startswith(DIRS.PROG_DIR):
            old_location = os.path.join(DIRS.PROG_DIR, 'version.txt')
            if os.path.isfile(old_location):
                # we did an --update with no --datadir,
                # so move version.txt into the right cache folder
                logger.debug(f'Moving {old_location} to {version_file}')
                move(old_location, version_file)

        if not os.path.isfile(version_file):
            version_string = 'Missing Version file'
            logger.debug(f'Version file [{version_file}] missing.')
            return version_string
        with open(version_file) as fp:
            current_version = fp.read().strip(' \n\r')

        if current_version:
            version_string = current_version
        else:
            version_string = 'Invalid Version file'
            return version_string
    elif 'package' in CONFIG['INSTALL_TYPE']:
        try:
            v = version.LAZYLIBRARIAN_HASH
        except AttributeError:
            v = "Unknown Version"
        version_string = v
    else:
        logger.error('Install Type not set - cannot get version value')
        version_string = 'No Type set'
        return version_string

    updated = update_version_file(version_string)
    if updated:
        logger.debug(f"Install type [{CONFIG['INSTALL_TYPE']}] Local Version is set to [{version_string}] ")
    else:
        logger.debug(f"Install type [{CONFIG['INSTALL_TYPE']}] Local Version is unchanged [{version_string}] ")

    return version_string


def get_current_git_branch():
    # Returns current branch name of installed version from GIT
    # return "NON GIT INSTALL" if INSTALL TYPE is not GIT
    # Can only work for GIT driven installs, so check install type
    logger = logging.getLogger(__name__)
    if CONFIG['INSTALL_TYPE'] != 'git':
        logger.debug('Non GIT Install doing get_current_git_branch')
        return 'NON GIT INSTALL'

    # use git rev-parse --abbrev-ref HEAD which returns the name of the current branch
    current_branch, _ = run_git('rev-parse --abbrev-ref HEAD')
    current_branch = str(current_branch)
    current_branch = current_branch.strip(' \n\r')

    if not current_branch:
        logger.error('Failed to return current branch value')
        return 'InvalidBranch'

    logger.debug(f'Current local branch of repo is [{current_branch}] ')

    return current_branch


def git_programs() -> list:
    """ git executables to try, unquoted for subprocess argument lists """
    programs = [CONFIG['GIT_PROGRAM'] or 'git']
    if platform.system().lower() == 'darwin':
        programs.append('/usr/local/git/bin/git')
    return programs


def git_remote_url() -> str:
    return f"https://{CONFIG['GIT_HOST']}/{CONFIG['GIT_USER']}/{CONFIG['GIT_REPO']}.git/"


def git_remote_branch() -> str:
    """ The branch to compare against, package installs follow master """
    branch = CONFIG['GIT_BRANCH'] or 'master'
    return 'master' if branch.lower() == 'package' else branch


def git_run_args() -> dict:
    """ subprocess.run arguments for git calls that reach the remote: never wait on a password prompt or a dead
        connection """
    return {'check': True, 'capture_output': True, 'text': True, 'encoding': 'utf-8', 'errors': 'replace',
            'timeout': 300,
            'env': {**os.environ, 'GIT_TERMINAL_PROMPT': '0'}}


def remote_head(url: str, branch: str) -> str:
    """ Latest commit on the remote branch, or empty if git can't tell us.
        An argument list rather than run_git, as url and branch come from config and run_git uses a shell """
    logger = logging.getLogger(__name__)
    for cur_git in git_programs():
        try:
            result = subprocess.run([cur_git, 'ls-remote', url, f'refs/heads/{branch}'], **git_run_args())
            return result.stdout.split('\t')[0].strip()
        except OSError as err:
            logger.debug(f"Unable to run {cur_git}: {err}")
        except subprocess.CalledProcessError as e:
            logger.error(f"Git execution failed: {(e.stderr or '').strip()}")
            return ''
        except subprocess.TimeoutExpired:
            logger.error(f'Git timed out reading {url}')
            return ''
    logger.warning('git not found - please ensure git executable is in your PATH')
    return ''


def fetch_branch(cur_git: str, tmp_dir: str, branch: str):
    """ Fetch the remote branch into an empty folder, commits and trees only """
    logger = logging.getLogger(__name__)
    # Initialize a temporary bare repository
    subprocess.run([cur_git, "init"], cwd=tmp_dir, **git_run_args())
    logger.debug("Initialised temporary repository")
    # Add the GitLab remote URL
    subprocess.run([cur_git, "remote", "add", "origin", git_remote_url()], cwd=tmp_dir, **git_run_args())
    logger.debug("Added remote url")
    # Perform a blobless fetch for the tracking branches.
    # This pulls commit logs/skeletons but skips all file downloads (blobs).
    fetch_cmd = [cur_git, "fetch", "--filter=blob:none", "origin", f"refs/heads/{branch}"]
    subprocess.run(fetch_cmd, cwd=tmp_dir, **git_run_args())
    logger.debug("Repository fetched")


# hash, short hash, commit date, parents, author and title, split by unit separators. The title goes last
# so a separator in it stays part of it, and with -z each commit ends with a NUL, which git doesn't allow in them.
GIT_LOG_FORMAT = '--format=%H%x1f%h%x1f%cI%x1f%P%x1f%an%x1f%s'


def git_commits(*logs: list, branch: str = '') -> list | None:
    """ Fetch the branch once and run git log with each list of arguments, FETCH_HEAD being the branch tip.
        Each result is a list of dicts with the fields the gitlab commits api uses, so callers can use either.
        None if git can't be run or can't answer, eg a hash it doesn't have """
    logger = logging.getLogger(__name__)
    branch = branch or git_remote_branch()
    with tempfile.TemporaryDirectory() as tmp_dir:
        for cur_git in git_programs():
            try:
                fetch_branch(cur_git, tmp_dir, branch)
                results = []
                for args in logs:
                    out = subprocess.run([cur_git, 'log', '-z', GIT_LOG_FORMAT, *args], cwd=tmp_dir, **git_run_args())
                    commits = []
                    for record in out.stdout.split('\0'):
                        fields = record.split('\x1f', 5)
                        if len(fields) == 6:
                            commits.append({'id': fields[0], 'short_id': fields[1], 'committed_date': fields[2],
                                            'parent_ids': fields[3].split(), 'author_name': fields[4],
                                            'title': fields[5]})
                    results.append(commits)
                return results
            except OSError as err:
                logger.debug(f"Unable to run {cur_git}: {err}")
            except subprocess.CalledProcessError as e:
                logger.debug(f"Git log failed: {(e.stderr or '').strip()}")
                return None
            except subprocess.TimeoutExpired:
                logger.debug('Git timed out reading the commit list')
                return None
    return None


def remote_python_requirement(branch: str) -> tuple[int, int] | None:
    """ Minimum python (major, minor) the remote branch declares in pyproject.toml requires-python,
        or None if it can't be read """
    logger = logging.getLogger(__name__)
    url = (f"{whatsnew.project_url()}/repository/files/pyproject.toml/raw"
           f"?ref={quote(branch, safe='')}")
    try:
        timeout = CONFIG.get_int('HTTP_TIMEOUT') or 30
        verify = (CONFIG['SSL_CERTS'] or True) if CONFIG.get_bool('SSL_VERIFY') else False
        r = requests.get(url, timeout=timeout, proxies=proxy_list(), impersonate='chrome', verify=verify)
        if r.status_code != 200:
            logger.debug(f"Reading requires-python: {url} returned {r.status_code}")
            return None
        match = re.search(r'^\s*requires-python\s*=\s*[\"\']\s*>=\s*(\d+)\.(\d+)', r.text, re.MULTILINE)
        if match:
            return int(match.group(1)), int(match.group(2))
        logger.debug(f"No requires-python found in {url}")
    except Exception as err:
        logger.debug(f"Reading requires-python from {url} failed, {type(err).__name__}: {err}")
    return None


def python_too_old_for_update() -> str:
    """ A message if the running python is older than the update needs, else empty.
        Updating anyway would leave an install that crashes at startup and can't update itself again.
        If the requirement can't be read we don't block the update """
    required = remote_python_requirement(git_remote_branch())
    if required and sys.version_info[:2] < required:
        return (f"Update needs Python {required[0]}.{required[1]} or later, "
                f"this is Python {sys.version_info[0]}.{sys.version_info[1]}. "
                f"Please upgrade Python before updating LazyLibrarian")
    return ''


def check_for_updates():
    """ Called at startup, from webserver with thread name WEBSERVER, or as a cron job """
    logger = logging.getLogger(__name__)
    auto_update = False
    suppress = False
    if 'Thread' in thread_name():
        thread_name("CRON-VERSIONCHECK")
        auto_update = CONFIG.get_bool('AUTO_UPDATE')

    db = database.DBConnection()
    columns = db.match('PRAGMA table_info(jobs)')
    if columns:
        logger.debug("Storing start time for VERSIONCHECK")
        db.upsert("jobs", {"Start": time.time()}, {"Name": "VERSIONCHECK"})
    db.close()

    logger.debug('Setting Install Type, Current & Latest Version and Commit status')
    get_install_type()
    CONFIG.set_str('CURRENT_VERSION', get_current_version())
    # if last dobytang version, force first gitlab version hash
    if CONFIG['CURRENT_VERSION'].startswith('45d4f24'):
        CONFIG.set_str('CURRENT_VERSION', 'd9002e449db276e0416a8d19423143cc677b2e84')
        CONFIG.set_int('GIT_UPDATED', 0)  # and ignore timestamp to force upgrade
    get_latest_version()
    # allow comparison of long and short hashes
    if CONFIG['LATEST_VERSION'].startswith(CONFIG['CURRENT_VERSION']):
        CONFIG.set_int('COMMITS_BEHIND', 0)
        lazylibrarian.COMMIT_LIST = ""
    else:
        commits, lazylibrarian.COMMIT_LIST = get_commit_difference_from_git()
        CONFIG.set_int('COMMITS_BEHIND', commits)
        if auto_update and commits > 0:
            for name in [n.name.lower() for n in list(threading.enumerate())]:
                for word in ['update', 'scan', 'import', 'sync', 'process']:
                    if word in name:
                        suppress = True
                        logger.warning(f'Suppressed auto-update as {name} running')
                        break

            if not suppress and '** MANUAL **' in lazylibrarian.COMMIT_LIST:
                suppress = True
                logger.warning('Suppressed auto-update as manual install needed')

            if not suppress:
                msg = python_too_old_for_update()
                if msg:
                    suppress = True
                    logger.warning(f'Suppressed auto-update: {msg}')

            if not suppress:
                plural = ''
                if commits > 1:
                    plural = 's'
                logger.info(f'Auto updating {commits} commit{plural}')
                lazylibrarian.SIGNAL = 'update'

    # testing - force a fake update
    # lazylibrarian.COMMIT_LIST = 'test update system'
    # lazylibrarian.SIGNAL = 'update'
    # lazylibrarian.CONFIG['COMMITS_BEHIND'] = 1
    # lazylibrarian.CONFIG['CURRENT_VERSION'] = 'testing'

    logger.debug(f"Update check complete. Behind {CONFIG['COMMITS_BEHIND']}")
    try:
        whatsnew.check_whats_new()
    except Exception as err:
        logger.warning(f"What's new check failed: {type(err).__name__} {err}")
    db = database.DBConnection()
    columns = db.match('PRAGMA table_info(jobs)')
    if columns:
        logger.debug("Storing finish time for VERSIONCHECK")
        db.upsert("jobs", {"Finish": time.time()}, {"Name": "VERSIONCHECK"})
    db.close()


def get_latest_version():
    # Return latest version from git
    # if GIT install return latest on current branch
    # if nonGIT install return latest from master
    created_at = ''
    install_type = CONFIG['INSTALL_TYPE'].split(' ')[0].lower()
    if install_type in ['git', 'source', 'package', 'docker']:
        latest_version, created_at = get_latest_version_from_git()
    elif install_type == 'win':
        latest_version = 'WINDOWS INSTALL'
    else:
        latest_version = 'UNKNOWN INSTALL'

    CONFIG.set_str('LATEST_VERSION', latest_version)
    if created_at:
        try:
            updated = int(time.mktime(datetime.datetime.fromisoformat(created_at).timetuple()))
            CONFIG.set_int('GIT_UPDATED', updated)
        except ValueError:
            pass
    return latest_version


def get_latest_version_from_git():
    # Don't call directly, use get_latest_version as wrapper.
    logger = logging.getLogger(__name__)
    logging.getLogger('urllib3.connectionpool').setLevel(logging.CRITICAL)
    latest_version = 'Unknown'
    created_at = ''

    # Can only work for non Windows driven installs, so check install type
    if CONFIG['INSTALL_TYPE'] == 'win':
        logger.debug('Error - should not be called under a windows install')
        latest_version = 'WINDOWS INSTALL'
    else:
        # check current branch value of the local git repo as folks may pull from a branch not master
        branch = CONFIG['GIT_BRANCH']

        if branch == 'InvalidBranch':
            logger.debug('Failed to get a valid branch name from local repo')
        else:
            branch = git_remote_branch()
            url = git_remote_url()
            try:
                latest_version = remote_head(url, branch)
                if not latest_version:
                    # no git, or it couldn't reach the remote
                    published = whatsnew.published_changes(branch)
                    if published:
                        logger.debug('Latest commit read from changes.json')
                        latest_version = published['latest']
                if not latest_version:
                    logger.warning('Could not get the latest commit from git')
                    latest_version = f'Not_Available_From_Git : {url}'
                else:
                     # should really be the hash creation datetime, but we don't have that
                     # and looking it up eats into the api limit.
                     # Only used as a marker for when we last checked for update
                    created_at = datetime.datetime.now().isoformat()
            except Exception as err:
                logger.warning(f'Could not get the latest commit from git: {type(err).__name__}')
                logger.error(f'for {url}: {str(err)}')
                latest_version = f'Not_Available_From_Git : {type(err).__name__} : {url}'

    return latest_version, created_at


def get_commit_difference_from_git() -> tuple[int, str]:
    """ See how many commits behind we are.
    Takes current latest version value and tries to diff it with the latest version in the current branch.
    Returns # of commits behind, and the list of commits as a string """
    logger = logging.getLogger(__name__)
    commit_list = ''
    commits = -1
    result = None

    if CONFIG['LATEST_VERSION'] and CONFIG['LATEST_VERSION'].startswith('Not_Available_From_Git'):
        commit_list = f"Unable to get latest version from {CONFIG['GIT_HOST']}"
        logger.info(commit_list)
        return commits, commit_list

    if not re.fullmatch('[0-9a-f]{7,40}', CONFIG['CURRENT_VERSION']) or \
            not re.fullmatch('[0-9a-f]{7,40}', CONFIG['LATEST_VERSION']):
        # eg 'No Version File', nothing git can compare
        commit_list = (f"Unknown version of lazylibrarian ({CONFIG['CURRENT_VERSION']})\n"
                       f"Run lazylibrarian with --update to identify your version")
        logger.info(commit_list)
        return commits, commit_list

    branch = git_remote_branch()
    with tempfile.TemporaryDirectory() as tmp_dir:
        for cur_git in git_programs():
            try:
                fetch_branch(cur_git, tmp_dir, branch)
                # Get the subject lines of log differences between the two hashes
                log_cmd = [
                    cur_git,
                    "log",
                    f"{CONFIG['CURRENT_VERSION']}..{CONFIG['LATEST_VERSION']}",
                    "--pretty=format:%s",
                ]
                result = subprocess.run(log_cmd, cwd=tmp_dir, **git_run_args())
                logger.debug("Differences collected")
                break
            except OSError as err:
                # not installed there, try the next one
                logger.debug(f"Unable to run {cur_git}: {err}")
            except subprocess.CalledProcessError as e:
                logger.error(f"Git execution failed: {(e.stderr or '').strip()}")
                return commits, commit_list
            except subprocess.TimeoutExpired:
                logger.error('Git timed out reading the commit list')
                return commits, commit_list

        if result is not None:
            titles = result.stdout.splitlines()
        else:
            newer = commits_between_published(whatsnew.published_changes(branch))
            if newer is None:
                logger.warning('git not found - please ensure git executable is in your PATH')
                return commits, commit_list
            logger.debug('Differences read from changes.json')
            # newest first, as git log lists them
            titles = [item.get('title') or '' for item in reversed(newer)]

        # Clean and split the output into a structured list
        temp_list = [line.strip() for line in titles if line.strip()]
        commits = len(temp_list)
        commit_list = '\n'.join(temp_list)
        if commits > 1:
            logger.info(f'New version is available. You are {commits} commits behind')
        elif commits == 1:
            logger.info('New version is available. You are one commit behind')
        elif commits == 0:
            logger.info('Lazylibrarian is up to date')
            if CONFIG['LATEST_VERSION'] == 'HEAD':
                commit_list = ''
                CONFIG.set_str('LATEST_VERSION', CONFIG['CURRENT_VERSION'])
        else:
            commit_list = (f"Unknown version of lazylibrarian ({CONFIG['CURRENT_VERSION']})\n"
                           "or error talking to the server, check the log for details")
            logger.info(commit_list)
    return commits, commit_list


def commits_between_published(published: dict | None) -> list | None:
    """ The commits from CURRENT_VERSION to LATEST_VERSION in changes.json, oldest first, None if it can't tell """
    if not published:
        return None
    return whatsnew.commits_between(published['commits'], CONFIG['CURRENT_VERSION'], CONFIG['LATEST_VERSION'])


def update_version_file(new_version_id):
    # Update version.txt located in LL cache dir.
    logger = logging.getLogger(__name__)
    version_path = os.path.join(DIRS.CACHEDIR, 'version.txt')

    try:
        with open(syspath(version_path)) as ver_file:
            current_version = ver_file.read().strip(' \n\r')
        if current_version == new_version_id:
            return False
    except Exception as err:
        logger.error(f"Unable to read current version from version.txt: {str(err)}")

    logger.debug(f"Updating [{version_path}] with value [{new_version_id}]")
    try:
        with open(syspath(version_path), 'w') as ver_file:
            ver_file.write(new_version_id)
        CONFIG.set_str('CURRENT_VERSION', new_version_id)
        return True

    except Exception as err:
        logger.error(f"Unable to write current version to version.txt: {str(err)}")
        return False


def update():
    TELEMETRY.record_usage_data('Version/Update')
    logger = logging.getLogger(__name__)
    logging.getLogger('urllib3.connectionpool').setLevel(logging.CRITICAL)
    logdir = DIRS.ensure_data_subdir('Logs')
    with open(os.path.join(logdir, 'upgrade.log'), 'a') as upgradelog:
        if CONFIG['INSTALL_TYPE'] == 'win':
            msg = 'Windows .exe updating not supported yet.'
            upgradelog.write(f"{time.ctime()} {msg}\n")
            logger.info(msg)
            return False
        if CONFIG['INSTALL_TYPE'] == 'package':
            msg = 'Please use your package manager to update'
            upgradelog.write(f"{time.ctime()} {msg}\n")
            logger.info(msg)
            return False
        if docker():
            msg = 'Docker does not allow upgrading the program inside the container,'
            msg += ' please rebuild your docker container instead'
            upgradelog.write(f"{time.ctime()} {msg}\n")
            logger.info(msg)
            return False
        msg = python_too_old_for_update()
        if msg:
            upgradelog.write(f"{time.ctime()} {msg}\n")
            logger.warning(msg)
            return False
        try:
            # try to create a backup in case the upgrade is faulty...
            backup_file = os.path.join(DIRS.PROG_DIR, "backup.tgz")
            msg = 'Backing up prior to upgrade'
            upgradelog.write(f"{time.ctime()} {msg}\n")
            logger.info(msg)
            dbbackup_file = ''
            if CONFIG['BACKUP_DB']:
                dbbackup_file, _ = dbbackup('upgrade')
            with tarfile.open(backup_file, mode='w:gz') as zf:
                prog_folders = ['data', 'init', 'lazylibrarian', 'LazyLibrarian.app', 'lib', 'unittests']
                for folder in prog_folders:
                    path = os.path.join(DIRS.PROG_DIR, folder)
                    for root, _, files in os.walk(path):
                        for item in files:
                            if not item.endswith('.pyc'):
                                base = root[len(DIRS.PROG_DIR) + 1:]
                                zf.add(os.path.join(root, item), arcname=os.path.join(base, item))
                for item in ['LazyLibrarian.py', 'epubandmobi.py', 'example_custom_notification.py',
                             'example_custom_notification.sh', 'example_ebook_convert.py', 'example_filetemplate.txt',
                             'example.genres.json', 'example_html_filetemplate.txt', 'example_logintemplate.txt',
                             'example.monthnames.json', 'updater.py', 'pyproject.toml']:
                    path = os.path.join(DIRS.PROG_DIR, item)
                    if os.path.exists(path):
                        zf.add(path, arcname=item)

            current_version = ''
            version_file = os.path.join(DIRS.CACHEDIR, 'version.txt')
            if os.path.isfile(version_file):
                with open(version_file) as fp:
                    current_version = fp.read().strip(' \n\r')
                zf.add(version_file, arcname='version.txt')
            zf.close()
            msg = f'Saved current version {current_version} to {backup_file}'
            upgradelog.write(f"{time.ctime()} {msg}\n")
            logger.info(msg)
        except Exception as err:
            msg = f"Failed to create backup: {str(err)}"
            upgradelog.write(f"{time.ctime()} {msg}\n")
            logger.error(msg)

        if CONFIG['INSTALL_TYPE'] == 'git':
            branch = get_current_git_branch()

            _, _ = run_git('stash clear')
            output, _ = run_git(f"pull --no-rebase origin {branch}")  # type: str

            if not output:
                msg = 'Couldn\'t download latest version'
                upgradelog.write(f"{time.ctime()} {msg}\n")
                logger.error(msg)
                return False

            for line in output.split('\n'):
                if 'Already up to date' in line:
                    msg = f"No update available: {str(output)}"
                    upgradelog.write(f"{time.ctime()} {msg}\n")
                    logger.info(msg)
                    with contextlib.suppress(OSError):
                        os.remove(backup_file)
                    with contextlib.suppress(OSError):
                        os.remove(dbbackup_file)
                    break
                if 'Aborting' in line or 'local changes' in line:
                    msg = f"Unable to update: {str(output)}"
                    upgradelog.write(f"{time.ctime()} {msg}\n")
                    logger.error(msg)
                    return False

            get_latest_version()
            update_version_file(CONFIG['LATEST_VERSION'])
            upgradelog.write(f"{time.ctime()} Updated version file to {CONFIG['LATEST_VERSION']}\n")
            CONFIG.set_str('CURRENT_VERSION', CONFIG['LATEST_VERSION'])
            return True

        if CONFIG['INSTALL_TYPE'] == 'source':
            tar_download_url = (f"https://{lazylibrarian.GITLAB_TOKEN}/{CONFIG['GIT_USER']}/"
                                f"{CONFIG['GIT_REPO']}/-/archive/{CONFIG['GIT_BRANCH']}/{CONFIG['GIT_REPO']}-"
                                f"{CONFIG['GIT_BRANCH']}.tar.gz")
            update_dir = os.path.join(DIRS.PROG_DIR, 'update')

            rmtree(update_dir, ignore_errors=True)
            os.mkdir(update_dir)

            try:
                msg = f"Downloading update from: {tar_download_url}"
                upgradelog.write(f"{time.ctime()} {msg}\n")
                logger.info(msg)
                proxies = proxy_list()
                timeout = CONFIG.get_int('HTTP_TIMEOUT')
                if tar_download_url.startswith('https') and CONFIG.get_bool('SSL_VERIFY'):
                    r = requests.get(tar_download_url, timeout=timeout, proxies=proxies,
                                     impersonate='chrome',
                                     verify=CONFIG['SSL_CERTS']
                                     if CONFIG['SSL_CERTS'] else True)
                else:
                    r = requests.get(tar_download_url, timeout=timeout, proxies=proxies, impersonate='chrome', verify=False)
            except requests.exceptions.Timeout:
                msg = f"Timeout retrieving new version from {tar_download_url}"
                upgradelog.write(f"{time.ctime()} {msg}\n")
                logger.error(msg)
                return False
            except Exception as err:
                errmsg = str(err)
                msg = f"Unable to retrieve new version from {tar_download_url}"
                msg += f", can't update: {errmsg}"
                upgradelog.write(f"{time.ctime()} {msg}\n")
                logger.error(msg)
                return False

            download_name = r.url.split('/')[-1]

            tar_download_path = os.path.join(DIRS.PROG_DIR, download_name)

            # Save tar to disk
            with open(syspath(tar_download_path), 'wb') as f:
                f.write(r.content)

            msg = f"Extracting file {tar_download_path}"
            upgradelog.write(f"{time.ctime()} {msg}\n")
            logger.info(msg)
            try:
                with tarfile.open(tar_download_path) as tar:
                    tar.extractall(update_dir)
            except Exception as err:
                msg = f'Failed to unpack tarfile {type(err).__name__} ({tar_download_path}): {str(err)}'
                upgradelog.write(f"{time.ctime()} {msg}\n")
                logger.error(msg)
                return False

            msg = f"Deleting file {tar_download_path}"
            upgradelog.write(f"{time.ctime()} {msg}\n")
            logger.info(msg)
            os.remove(syspath(tar_download_path))

            # Find update dir name
            update_dir = make_unicode(update_dir)
            logger.debug(f"update_dir [{update_dir}]")
            update_dir_contents = [x for x in listdir(update_dir) if path_isdir(os.path.join(update_dir, x))]
            if len(update_dir_contents) != 1:
                msg = f"Invalid update data, update failed: {str(update_dir_contents)}"
                upgradelog.write(f"{time.ctime()} {msg}\n")
                logger.error(msg)
                return False
            content_dir = os.path.join(update_dir, update_dir_contents[0])
            logger.debug(f"update_dir_contents [{str(update_dir_contents)}]")
            logger.debug(f"Walking {content_dir}")
            # walk temp folder and move files to main folder
            for rootdir, _, filenames in os.walk(content_dir):
                rootdir = rootdir[len(content_dir) + 1:]
                for curfile in filenames:
                    old_path = os.path.join(content_dir, rootdir, curfile)
                    new_path = os.path.join(DIRS.PROG_DIR, rootdir, curfile)
                    if old_path == new_path:
                        msg = (f"PROG_DIR [{DIRS.PROG_DIR}] content_dir [{content_dir}] rootdir [{rootdir}] "
                               f"curfile [{curfile}]")
                        upgradelog.write(f"{time.ctime()} {msg}\n")
                        logger.error(msg)
                    if curfile.endswith('.dll'):
                        # can't update a dll on windows if it's mapped into the system
                        # but as the dll doesn't change just skip past it.
                        # If we need to update it in the future we will need to rename it
                        # or use a different upgrade mechanism
                        logger.debug(f"Skipping {curfile}")
                    else:
                        with contextlib.suppress(OSError):
                            os.remove(syspath(new_path))
                        os.renames(syspath(old_path), syspath(new_path))

            # Update version.txt and timestamp
            get_latest_version()
            update_version_file(CONFIG['LATEST_VERSION'])
            upgradelog.write(f"{time.ctime()} Updated version file to {CONFIG['LATEST_VERSION']})\n")
            CONFIG.set_str('CURRENT_VERSION', CONFIG['LATEST_VERSION'])
            return True

        msg = "Cannot perform update - Install Type not set"
        upgradelog.write(f"{time.ctime()} {msg}\n")
        logger.error(msg)
        return False
