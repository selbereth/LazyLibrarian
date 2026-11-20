#  This file is part of Lazylibrarian.
#
#  Lazylibrarian is free software':'you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  Lazylibrarian is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with Lazylibrarian.  if not, see <http://www.gnu.org/licenses/>.

########
# Author: /u/anonymous_rocketeer
# THIS PROGRAM COMES WITH ABSOLUTELY NO WARRANTY
# Please download only public domain books ;)
########

"""
A Simple Ebook downloading bot.
Much credit to Joel Rosdahl for his irc package:
https://github.com/jaraco/irc
This code is of debatable quality, but as far as I can tell, it works.
Use at your own risk
"""

import logging
import os
import shlex
import struct
import time
import zipfile

try:
    import irc.bot as irc_bot
    import irc.client as irc_client
    import irc.strings as irc_strings
    from jaraco.stream import buffer
except ModuleNotFoundError:
    irc_bot = None
    irc_client = None
    irc_strings = None
    buffer = None

import lazylibrarian
from lazylibrarian.blockhandler import BLOCKHANDLER
from lazylibrarian.configtypes import ConfigDict
from lazylibrarian.filesystem import DIRS, path_isfile, remove_file
from lazylibrarian.formatter import check_int, md5_utf8, size_in_bytes, today

# Prevents a common UnicodeDecodeError when downloading from many sources that don't use utf-8
if irc_client:
    irc_client.ServerConnection.buffer_class = buffer.LenientDecodingLineBuffer

# Search bots answer within seconds (about 20 s for a 1000-line list), so a search
# that has had no file after 90 s found nothing; LazyLibrarian waits for each one.
# Downloads use dltimeout.
searchtimeout = 90
dltimeout = 360
# The server must welcome us within this, or the bot gives up instead of retrying.
registertimeout = 120


def has_results(fname):
    """True if fname is a zipped results list with at least one '!user file' line,
    the only format irc_results() reads."""
    try:
        with zipfile.ZipFile(fname) as data:
            for member in data.namelist():
                if '.txt' in member.lower():
                    with data.open(member) as ourfile:
                        return any(line.startswith(b'!') for line in ourfile)
    except (zipfile.BadZipFile, OSError):
        pass
    return False


try:
    class IrcBot(irc_bot.SingleServerIRCBot):
        def __init__(self, searchterm,  localfolder, channel, nickname, filename, server, port=6667,
                     searchtype="@search",):
            port = check_int(port, 6667)
            irc_bot.SingleServerIRCBot.__init__(
                self, [(server, port)], nickname, nickname)
            self.channel = channel
            self.searchterm = searchterm
            self.havebook = False
            self.localfolder = localfolder
            self.logger = logging.getLogger(__name__)
            self.dlcommslogger = logging.getLogger('special.dlcomms')
            self.searchtype = searchtype
            self.filename = filename
            self.basenick = nickname
            self.nick_tries = 0
            self.welcomed = False
            self.offers = 0
            self.transfers = {}
            # Timeouts run on the reactor thread, the one blocked in start(), so die()
            # really ends the bot. From a threading.Timer, die()'s sys.exit() only ended
            # the timer thread, and the disconnect made the bot reconnect and search
            # again forever, with irc_query's caller waiting on it.
            self.reactor.scheduler.execute_after(registertimeout, self.handle_register_timeout)

        def on_nicknameinuse(self, c, err):
            # handle username conflicts. Before registration get_nickname() still
            # returns the first nick, so appending "_" to it retried one taken nick
            # forever. Number the attempts instead, inside a 12-character NICKLEN.
            self.nick_tries += 1
            if self.nick_tries > 20:
                self.logger.debug("No free IRC nick")
                self.die()
            suffix = str(self.nick_tries)
            c.nick(f"{self.basenick[:12 - len(suffix)]}{suffix}")

        def on_welcome(self, c, err):
            self.dlcommslogger.debug("on_welcome")
            self.welcomed = True
            c.join(self.channel)
            # a download can wait in the bot's queue for minutes before its DCC SEND
            timeout = dltimeout if self.searchtype.startswith('!') else searchtimeout
            self.reactor.scheduler.execute_after(timeout, self.handle_timeout)
            self.connection.privmsg(self.channel, f"{self.searchtype} {self.searchterm}")

            if self.searchtype.startswith('!'):
                self.logger.debug(f"Downloading {self.filename} ...\n")
            else:
                self.logger.debug(f"Searching for {self.searchterm} ...\n")

        def handle_register_timeout(self):
            if not self.welcomed:
                self.logger.debug("IRC server did not accept our connection in time")
                self.die()

        def handle_timeout(self):
            if self.transfers:
                # a file is still arriving
                self.reactor.scheduler.execute_after(30, self.handle_timeout)
                return
            self.logger.debug("No search results found")
            self.die()

        def _on_disconnect(self, connection, event):
            # One-shot bot: never reconnect. Whatever dropped the server connection
            # (our die(), a kick, a server timeout), leave start()'s reactor loop.
            self._drop_transfers()
            raise SystemExit(0)

        def _drop_transfers(self):
            # Pop before disconnecting: dcc.disconnect() fires on_dcc_disconnect,
            # which must not find the half-received file.
            while self.transfers:
                dcc, transfer = self.transfers.popitem()
                transfer['file'].close()
                remove_file(transfer['path'])
                dcc.disconnect()

        def shutdown(self):
            """Close everything without firing events, after start() returned or raised."""
            self._drop_transfers()
            if self.connection.is_connected():
                self.connection.socket.close()

        def on_ctcp(self, connection, event):
            self.dlcommslogger.debug("on_ctcp")
            # Handle the actual download
            payload = event.arguments[1] if len(event.arguments) > 1 else ''
            parts = shlex.split(payload)

            if len(parts) != 5:  # Check if it's a DCC SEND
                return  # If not, we don't care what it is

            command, filename, peer_address, peer_port, size = parts
            if command != "SEND":
                return
            self.dlcommslogger.debug("Receiving Data:")
            self.logger.debug(payload)
            self.logger.debug(f"peer sending file on port {str(peer_port)}")
            # One file per offer: several search bots can answer the same @search
            self.offers += 1
            # Exactly where irc_results() and irc_dl_method() look. sanitize() on the
            # whole path turned every '/' into '_' (a relative file in the unwritable
            # working directory), so no IRC search or download could be saved.
            target = os.path.join(self.localfolder, self.filename)
            if os.path.dirname(os.path.realpath(target)) != os.path.realpath(self.localfolder):
                self.logger.warning(f"Not saving {self.filename}: outside {self.localfolder}")
                return
            path = f"{target}.part{self.offers}"
            self.logger.debug(f"writing file {path}")
            dcc = self.dcc("raw")
            self.transfers[dcc] = {'path': path, 'file': open(path, "wb"), 'bytes': 0,
                                   'sender': event.source.nick}
            dcc.connect(irc_client.ip_numstr_to_quad(peer_address), int(peer_port))

        def on_dccmsg(self, connection, event):
            transfer = self.transfers.get(connection)
            if not transfer:
                return
            data = event.arguments[0]
            transfer['file'].write(data)
            transfer['bytes'] += len(data)
            connection.send_bytes(struct.pack("!I", transfer['bytes'] & 0xFFFFFFFF))

        def on_dcc_disconnect(self, connection, event):
            transfer = self.transfers.pop(connection, None)
            if not transfer:
                return
            transfer['file'].close()
            self.logger.debug(f"Received file {transfer['path']} ({transfer['bytes']} bytes) "
                              f"from {transfer['sender']}.\n")
            if not self.searchtype.startswith('!') and not has_results(transfer['path']):
                # Another search bot's reply in a format irc_results() can't read (on
                # undernet #bookz, Oatmeal answers before SearchOok): wait for the next.
                self.logger.debug(f"Ignoring results from {transfer['sender']}: no '!' lines")
                remove_file(transfer['path'])
                return
            os.replace(transfer['path'], transfer['path'].rsplit('.part', 1)[0])
            self.die()  # exit when the download finishes

        def search(self, searchterm):
            self.connection.privmsg(self.channel, searchterm)
except Exception as e:
    logger = logging.getLogger(__name__)
    logger.debug(f"IRC module is disabled: {str(e)}")


def irc_query(provider: ConfigDict, filename, searchterm, searchtype, cache=True):
    logg = logging.getLogger(__name__)
    cachelogger = logging.getLogger('special.cache')
    if not irc_client:
        BLOCKHANDLER.block_provider(provider['SERVER'], 'IRC module not loaded')
    if BLOCKHANDLER.is_blocked(provider['SERVER']):
        msg = f"{provider['SERVER']} is blocked"
        logg.warning(msg)
        return ''

    if not searchtype:
        searchtype = provider['SEARCH']

    cache_location = os.path.join(DIRS.CACHEDIR, "IRCCache")
    if cache:
        if searchterm:
            myhash = md5_utf8(provider['SERVER'] + provider['CHANNEL'] + searchterm)
        else:
            myhash = md5_utf8(provider['SERVER'] + provider['CHANNEL'] + searchtype)
        valid_cache = False
        hashfilename = os.path.join(cache_location, f"{myhash}.irc")
        # cache results so we can do multiple searches for the same author
        # or multiple search types for a book without hammering the irc provider
        # expire cache after 2 hours, there might be new additions
        expiry = check_int(lazylibrarian.IRC_CACHE_EXPIRY, 2 * 3600)

        if path_isfile(hashfilename):
            cache_modified_time = os.stat(hashfilename).st_mtime
            time_now = time.time()
            if cache_modified_time < time_now - expiry:
                # Cache entry is too old, delete it
                cachelogger.debug(f"Expiring {myhash}")
                remove_file(hashfilename)
            else:
                valid_cache = True

        if valid_cache:
            lazylibrarian.CACHE_HIT = int(lazylibrarian.CACHE_HIT) + 1
            cachelogger.debug(f"CacheHandler: Returning CACHED response {hashfilename} for {searchterm}")
            return None

        lazylibrarian.CACHE_MISS = int(lazylibrarian.CACHE_MISS) + 1

    bot = IrcBot(searchterm, cache_location, provider['CHANNEL'], provider['BOTNICK'], filename,
                 provider['SERVER'], 6667, searchtype)
    try:
        bot.start()
    except Exception as e:
        # A handler error used to end this thread with the server socket still open
        logg.error(f"IRC {provider['SERVER']} {provider['CHANNEL']}: {type(e).__name__}: {e}")
    finally:
        bot.shutdown()
    return None


def irc_results(provider: ConfigDict, fname,):
    # Open the zip file, extract the txt
    # for each line that starts with !
    # user is first word
    # filename is rest up to ::INFO:: or "\r"
    # if ::INFO:: in line, following word is size including unit
    # if \r- in line last two words are size/unit
    logg = logging.getLogger(__name__)
    results = []
    tor_date = today()
    logg.debug(f"Checking results in {fname}")
    if fname and zipfile.is_zipfile(fname):
        try:
            data = zipfile.ZipFile(fname)
            if data:
                our_member = None
                for member in data.namelist():
                    if '.txt' in member.lower():
                        our_member = member
                        break

                if our_member:
                    with data.open(our_member) as ourfile:
                        new_line = '!'
                        while new_line:
                            new_line = ourfile.readline()
                            lyne = new_line.decode('utf-8').rstrip()
                            if lyne.startswith('!'):
                                user, remainder = lyne.split(' ', 1)
                                filename = ''
                                size = ''
                                if '::INFO::' in remainder:
                                    filename, size = remainder.split('::INFO::', 1)
                                elif '\r-' in remainder:
                                    filename, remainder = remainder.split('\r-', 1)
                                    words = remainder.strip().split()
                                    size = words[-2]
                                    units = words[-1]
                                    size = size + units

                                if filename and size:
                                    filename = filename.strip()
                                    size = size_in_bytes(str(size))

                                    results.append({
                                        'tor_prov': provider['SERVER'],
                                        'tor_title': filename,
                                        'tor_url': user,
                                        'tor_size': str(size),
                                        'tor_date': tor_date,
                                        'tor_feed': provider['NAME'],
                                        'tor_type': 'irc',
                                        'priority': provider['DLPRIORITY'],
                                        'dispname': provider['DISPNAME'],
                                        'types': provider['DLTYPES'],
                                    })
                else:
                    logger.error(f"No results file found in {fname}")
            else:
                logger.error(f"No zip data in {fname}")
        except Exception as err:
            logger.error(f"Error reading results: {str(err)}")
    return results
