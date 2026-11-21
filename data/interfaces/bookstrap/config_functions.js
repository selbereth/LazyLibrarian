<script type="text/javascript">
    (function() {
        document.addEventListener("DOMContentLoaded", function () {
            // Checkbox handler, plus either hide/show or slide it down/up
            function toggleElement(checkboxId, elementId, reverse=false) {
                function updateState(state, useSlide) {
                    const showit = (state ? !reverse : reverse) //  XOR in js
                    if (useSlide) {
                        $(elementId)[showit ? "slideDown" : "slideUp"]();
                    } else {
                        $(elementId)[showit ? "show" : "hide"]();
                    }
                }
                const checked = $(checkboxId).is(":checked");
                updateState(checked, false);

                $(checkboxId).click(function () {
                    updateState(this.checked, true);
                })
            }

            // Handler for dropdown that has a detailed element (Log options)
            function toggleSelectElement(selectId, elementId, detailedValue) {
                function updateState(state) {
                    $(elementId)[state ? "show" : "hide"]();
                }
                const selectedValue = $(selectId).val();
                const show_detailed = selectedValue === detailedValue;
                updateState(show_detailed)

                $(selectId).change(function() {
                    updateState( $(selectId).val() === detailedValue);
                });
            }

            // Register all the elements that need to react to change of state
            // Interface
            toggleElement("#https_enabled", "#https_options");
            toggleElement("#ssl_verify", "#ssl_options");
            toggleElement("#user_accounts", "#admin_options");
            toggleElement("#user_accounts", "#rss_options");
            toggleElement("#user_accounts", "#webserver_options", true);
            toggleElement("#api_enabled", "#api_options");
            toggleElement("#proxy_auth", "#proxy_auth_options");
            toggleElement("#proxy_register", "#proxy_register_options");
            toggleElement("#opds_enabled", "#opdsoptions");
            toggleElement("#audio_tab", "#graudio_options"); // A sub-setting on the Importing page
            toggleSelectElement("#log_type", "#debug_options", "Debug");

            //Downloaders
            toggleElement("#tor_downloader_deluge", "#deluge_options");
            toggleElement("#tor_downloader_transmission", "#transmission_options");
            toggleElement("#tor_downloader_rtorrent", "#rtorrent_options");
            toggleElement("#tor_downloader_utorrent", "#utorrent_options");
            toggleElement("#tor_downloader_qbittorrent", "#qbittorrent_options");
            toggleElement("#tor_downloader_blackhole", "#tor_blackhole_options");
            toggleElement("#nzb_downloader_sabnzbd", "#sabnzbd_options");
            toggleElement("#nzb_downloader_nzbget", "#nzbget_options");
            toggleElement("#use_synology", "#synology_options");
            toggleElement("#nzb_downloader_blackhole", "#nzb_blackhole_options");
            toggleElement("#opds_authentication", "#opdscredentials");

            // Importing
            toggleElement("#ol_use_dump", "#ol_dump_options");
            toggleElement("#hc_api", "#hc_options");
            toggleElement("#hc_sync", "#hcsync_options");
            toggleElement("#hc_syncreadonly", "#hc_sync_limit_group", true);
            toggleElement("#gr_sync", "#grsync_options");
            toggleElement("#gr_syncuser", "#gruser_options");
            toggleElement("#gr_syncuser", "#grlibrary_options");

            // Providers
            toggleElement("#show_direct_prov", "#direct_prov");
            toggleElement("#show_newz_prov", "#newz_prov");
            toggleElement("#show_torz_prov", "#torz_prov");
            toggleElement("#show_rss_prov", "#rss_prov");
            toggleElement("#show_tor_prov", "#tor_prov");
            toggleElement("#show_irc_prov", "#irc_prov");
            toggleElement("#rss_enabled", "#rssoptions");

            // Processing
            toggleElement("#calibre_use_server", "#calibre_options");

            // Notifications
            toggleElement("#use_twitter", "#twitteroptions");
            toggleElement("#use_boxcar", "#boxcaroptions");
            toggleElement("#use_pushbullet", "#pushbulletoptions");
            toggleElement("#use_pushover", "#pushoveroptions");
            toggleElement("#use_androidpn", "#androidpnoptions");
            toggleElement("#androidpn_broadcast", "#androidpn_username");
            toggleElement("#use_prowl", "#prowloptions");
            toggleElement("#use_growl", "#growloptions");
            toggleElement("#use_telegram", "#telegramoptions");
            toggleElement("#use_slack", "#slackoptions");
            toggleElement("#use_custom", "#customoptions");
            toggleElement("#use_email", "#emailoptions");
            toggleElement("#use_email_custom_format", "#email_custom_format_options");

            // Telemetry
            toggleElement("#telemetry_enable", "#telemetry_options");
        });
    })();

    function initThisPage()
    {
        "use strict";
        // when the page first loads, hide all tab headers and panels
        $("li[role='presentation']").attr("aria-selected", "false");
        $("li[role='presentation']").removeClass('active');
        //$("div[role='tabpanel']").attr("aria-hidden", "true");
        $("div[role='tab-table']").removeClass('active');
        // which one do we want to show
        const tabnum = $("#config_tab_num").val();
        const tabid = $("#" + tabnum);
        const tabpanel = tabid.attr('aria-controls');
        const tabpanelid = $("#" + tabpanel);

             if ( tabnum === '8' )  {
                $("#savefilters").removeClass('hidden');
                $("#loadfilters").removeClass('hidden');
            }
            else {
                    $("#savefilters").addClass('hidden');
                    $("#loadfilters").addClass('hidden');
            }
             if ( tabnum === '4' )  {
                $("#showblocked").removeClass('hidden');
            }
            else {
                    $("#showblocked").addClass('hidden');
            }

        // show the tab header and panel we want
        tabpanelid.addClass('active');
        tabid.attr("aria-selected", "true");
        tabid.addClass('active');
        $("div[role='tab-table']").removeClass('hidden');

        // when a tab is clicked
        $("li[role='presentation']").click(function(){
            const tabnum = $(this).attr('id');
            $("#config_tab_num").val(tabnum);
            $.get('set_current_tabs', {'config_tab': tabnum });
             if ( tabnum === '8' )  {
                $("#savefilters").removeClass('hidden');
                $("#loadfilters").removeClass('hidden');
            }
            else {
                    $("#savefilters").addClass('hidden');
                    $("#loadfilters").addClass('hidden');
            }
             if ( tabnum === '4' )  {
                $("#showblocked").removeClass('hidden');
            }
            else {
                    $("#showblocked").addClass('hidden');
            }
         });

        $('#showblocked').on('click', function() {
            $.get('showblocked', function(data) {
                bootbox.dialog({
                    title: ${_js('Provider Status')},
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        prompt: {
                            label: ${_js('Clear Blocklist')},
                            className: 'btn-danger',
                            callback: function(){ $.get("clearblocked", function(e) {}); }
                        },
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $("button[role='testprov']").on('click', function() {
            let prov = $(this).val();
            let host = ""
            let api = ""
            if ( 'KAT TPB TDL LIME'.indexOf(prov) >= 0 ) {
                host = $("#" + prov.toLowerCase() + "_host").val();
                api = $("#" + prov.toLowerCase() + "_seeders").val();
            }
            if ( 'BFI'.indexOf(prov) >= 0 ) {
                host = $("#" + prov.toLowerCase() + "_host").val();
            }
            if ( 'BOK'.indexOf(prov) >= 0 ) {
                host = $("#" + prov.toLowerCase() + "_host").val();
                let email = $("#" + prov.toLowerCase() + "_email").val();
                let pass = $("#" + prov.toLowerCase() + "_pass").val();
                let langs = $("#" + prov.toLowerCase() + "_search_lang").val();
                api = email + ' : ' + pass + ' : ' + langs
            }
            if ( prov === 'WEBSHARE' ) {
                let user = $("#webshare_user").val();
                let pass = $("#webshare_pass").val();
                api = user + ' : ' + pass
            }
            if ( prov.indexOf('gen_') === 0 ) {
                host = $("#" + prov.toLowerCase() + "_host").val();
                api = $("#" + prov.toLowerCase() + "_search").val();
            }
            if ( prov.indexOf('newznab_') === 0 ) {
                host = $("#" + prov.toLowerCase() + "_host").val();
                api = $("#" + prov.toLowerCase() + "_api").val();
            }
            if ( prov.indexOf('torznab_') === 0 ) {
                host = $("#" + prov.toLowerCase() + "_host").val();
                let ap = $("#" + prov.toLowerCase() + "_api").val();
                let seed = $("#" + prov.toLowerCase() + "_seeders").val();
                api = ap + ' : ' + seed
            }
            if ( prov.indexOf('rss_') === 0 ) {
                host = $("#" + prov.toLowerCase() + "_host").val();
            }
            if ( prov.indexOf('irc_') === 0 ) {
                let server = $("#" + prov.toLowerCase() + "_server").val();
                let channel = $("#" + prov.toLowerCase() + "_channel").val();
                host = server + ' : ' + channel
                let nick = $("#" + prov.toLowerCase() + "_botnick").val();
                let search = $("#" + prov.toLowerCase() + "_search").val();
                api = nick + ' : ' + search
            }
            if ( prov.indexOf('apprise_') === 0 ) {
                host = $("#" + prov.toLowerCase() + "_url").val();
                let s = ($("#" + prov.toLowerCase() + "_snatch").prop('checked') === true) ? '1' : '0';
                let d = ($("#" + prov.toLowerCase() + "_download").prop('checked') === true) ? '1' : '0';
                api = s + ':' + d
            }
            $("#myAlert").removeClass('hidden');
            $.get('testprovider', {'name': prov, 'host': host, 'api': api},
            function(data) {
                $("#myAlert").addClass('hidden');
                bootbox.dialog({
                    title: ${_js('Test Result')},
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $('#show_stats').on('click', function() {
            $.get('show_stats', function(data) {
                bootbox.dialog({
                    title: ${_js('Database Stats')},
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $('#show_jobs').on('click', function() {
            $.get('show_jobs', function(data) {
                bootbox.dialog({
                    title: ${_js('Job Status')},
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        stopit: {
                            label: '<i class="fa fa-ban"></i> ' + ${_js('Stop Jobs')},
                            className: 'btn-warning',
                            callback: function(){ $.get("stop_jobs", function(e) {}); }
                        },
                        restart: {
                            label: '<i class="fa fa-sync"></i> ' + ${_js('Restart Jobs')},
                            className: 'btn-info',
                            callback: function(){ $.get("restart_jobs", function(e) {}); }
                        },
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $('#show_apprise').on('click', function() {
            $.get('show_apprise', function(data) {
                bootbox.dialog({
                    title: ${_js('Supported Types')},
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $('#ol_dump_sync_now').on('click', function() {
            $.get("force_openlibrary_dump", function(data) {
                let msg = data.success ? ${_js('OpenLibrary bulk-dump sync started - check the log for progress.')} : (data.error || ${_js('Failed to start sync.')});
                bootbox.dialog({
                    title: ${_js('OpenLibrary Dump Sync')},
                    message: msg,
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $('#test_sabnzbd').on('click', function() {
            let host = $.trim($("#sab_host").val());
            let port = $.trim($("#sab_port").val());
            let user = $.trim($("#sab_user").val());
            let pwd = $.trim($("#sab_pass").val());
            let api = $.trim($("#sab_api").val());
            let cat = $.trim($("#sab_cat").val());
            let subdir = $.trim($("#sab_subdir").val());
            $.get("test_sabnzbd", {'host': host, 'port': port, 'user': user, 'pwd': pwd, 'api': api, 'cat': cat, 'subdir': subdir},
            function(data) {
                bootbox.dialog({
                    title: ${_js('%(name)s Connection')}.replace('%(name)s', 'SABnzbd'),
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $('#test_nzbget').on('click', function() {
            let host = $.trim($("#nzbget_host").val());
            let port = $.trim($("#nzbget_port").val());
            let user = $.trim($("#nzbget_user").val());
            let pwd = $.trim($("#nzbget_pass").val());
            let cat = $.trim($("#nzbget_category").val());
            let pri = $.trim($("#nzbget_priority").val());
            $.get('test_nzbget', {'host': host, 'port': port, 'user': user, 'pwd': pwd, 'cat': cat, 'pri': pri},
                function(data) {
                bootbox.dialog({
                    title: ${_js('%(name)s Connection')}.replace('%(name)s', 'NZBget'),
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        function pollConfigLangRefreshStatus() {
            $.get('language_refresh_status', function(data) {
                if (data && data.running) {
                    $('#config_langrefreshstatus').text(${_js('Running: checked %(checked)s of %(total)s (%(updated)s updated, %(restored)s restored)')}
                        .replace('%(checked)s', data.checked).replace('%(total)s', data.total)
                        .replace('%(updated)s', data.updated).replace('%(restored)s', data.unignored));
                    setTimeout(pollConfigLangRefreshStatus, 2000);
                } else if (data && data.total) {
                    $('#config_langrefreshstatus').text(${_js('Done: checked %(total)s, %(updated)s updated, %(restored)s restored')}
                        .replace('%(total)s', data.total).replace('%(updated)s', data.updated)
                        .replace('%(restored)s', data.unignored));
                }
            }, 'json');
        }
        pollConfigLangRefreshStatus();

        $('#lang_refresh_now').on('click', function() {
            bootbox.confirm({
                title: ${_js('Refresh Book Languages')},
                message: ${_js('Re-evaluate languages across candidate books in the database using title, description, and smart language heuristics. This fixes short-title false positives (e.g. English books misclassified as German/French/Spanish), resolves Unknown languages, and restores books falsely marked Ignored due to invalid language. Runs safely as a background job.')},
                buttons: {
                    confirm: { label: ${_js('Start')}, className: "btn-primary" },
                    cancel: { label: ${_js('Cancel')}, className: "btn-default" }
                },
                callback: function(result) {
                    if (!result) return;
                    $.get('force_language_refresh', function(data) {
                        if (data.error) {
                            bootbox.alert(data.error);
                        } else {
                            pollConfigLangRefreshStatus();
                        }
                    }, 'json');
                }
            });
        });

        $('#test_synology').on('click', function() {
            let host = $.trim($("#synology_host").val());
            let port = $.trim($("#synology_port").val());
            let user = $.trim($("#synology_user").val());
            let pwd = $.trim($("#synology_pass").val());
            let dir = $.trim($("#synology_dir").val());
            $.get('test_synology', {'host': host, 'port': port, 'user': user, 'pwd': pwd, 'dir': dir},
                function(data) {
                bootbox.dialog({
                    title: ${_js('%(name)s Connection')}.replace('%(name)s', 'Synology'),
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $('#test_deluge').on('click', function() {
            let host = $.trim($("#deluge_host").val());
            let base = $.trim($("#deluge_base").val());
            let cert = $.trim($("#deluge_cert").val());
            let port = $.trim($("#deluge_port").val());
            let user = $.trim($("#deluge_user").val());
            let pwd = $.trim($("#deluge_pass").val());
            let label = $.trim($("#deluge_label").val());
            $.get("test_deluge", {'host': host, 'port': port, 'base': base, 'cert': cert, 'user': user, 'pwd': pwd, 'label': label},
                function(data) {
                    bootbox.dialog({
                    title: ${_js('%(name)s Connection')}.replace('%(name)s', 'Deluge'),
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $('#test_transmission').on('click', function() {
            let host = $.trim($("#transmission_host").val());
            let port = $.trim($("#transmission_port").val());
            let base = $.trim($("#transmission_base").val());
            let user = $.trim($("#transmission_user").val());
            let pwd = $.trim($("#transmission_pass").val());
            $.get('test_transmission', {'host': host, 'port': port, 'base': base, 'user': user, 'pwd': pwd},
                function(data) {
                bootbox.dialog({
                    title: ${_js('%(name)s Connection')}.replace('%(name)s', 'Transmission'),
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $('#test_qbittorrent').on('click', function() {
            let host = $.trim($("#qbittorrent_host").val());
            let port = $.trim($("#qbittorrent_port").val());
            let base = $.trim($("#qbittorrent_base").val());
            let user = $.trim($("#qbittorrent_user").val());
            let pwd = $.trim($("#qbittorrent_pass").val());
            let label = $.trim($("#qbittorrent_label").val());
            let ignore_ssl = $("#qbittorrent_ignore_ssl").is(':checked') ? '1' : '0';
            $.get('test_qbittorrent', {'host': host, 'port': port, 'base': base, 'user': user, 'pwd': pwd, 'label': label, 'ignore_ssl': ignore_ssl},
                function(data) {
                bootbox.dialog({
                    title: ${_js('%(name)s Connection')}.replace('%(name)s', 'qBittorrent'),
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $('#test_utorrent').on('click', function() {
            let host = $.trim($("#utorrent_host").val());
            let port = $.trim($("#utorrent_port").val());
            let base = $.trim($("#utorrent_base").val());
            let user = $.trim($("#utorrent_user").val());
            let pwd = $.trim($("#utorrent_pass").val());
            let label = $.trim($("#utorrent_label").val());
            $.get('test_utorrent', {'host': host, 'port': port, 'base': base, 'user': user, 'pwd': pwd, 'label': label},
                function(data) {
                bootbox.dialog({
                    title: ${_js('%(name)s Connection')}.replace('%(name)s', 'uTorrent'),
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $('#test_rtorrent').on('click', function() {
            let host = $.trim($("#rtorrent_host").val());
            let dir = $.trim($("#rtorrent_dir").val());
            let user = $.trim($("#rtorrent_user").val());
            let pwd = $.trim($("#rtorrent_pass").val());
            let label = $.trim($("#rtorrent_label").val());
            $.get('test_rtorrent', {'host': host, 'dir': dir, 'user': user, 'pwd': pwd, 'label': label},
                function(data) {
                bootbox.dialog({
                    title: ${_js('%(name)s Connection')}.replace('%(name)s', 'rTorrent'),
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $('#sysinfo').on('click', function() {
            $.get('log_header', function(data) {
                bootbox.dialog({
                    title: ${_js('System Info')},
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $('#savefilters').on('click', function() {
            $.get('save_filters', function(data) {
                bootbox.dialog({
                    title: ${_js('Export Filters')},
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $('#loadfilters').on('click', function() {
            $.get('load_filters', function(data) {
                bootbox.dialog({
                    title: ${_js('Import Filters')},
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $('#test_hc_token').click(function () {
            let hc_token = $.trim($("#hc_token").val());
            $.get("test_hcauth", {'hc_token': hc_token},
                function (data) {
                    bootbox.dialog({
                        title: ${_js('Test HardCover Token')},
                        message: '<pre>' + data + '</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
        });

        function keyTest(btn, field, url, title) {
            $(btn).click(function () {
                let params = {};
                params[field] = $.trim($("#" + field).val());
                $.get(url, params, function (data) {
                    bootbox.dialog({
                        title: title,
                        message: '<pre>' + $('<div>').text(data).html() + '</pre>',
                        buttons: {primary: {label: ${_js('Close')}, className: 'btn-primary'}}
                    });
                });
            });
        }
        keyTest('#test_gb_api', 'gb_api', 'test_gbapi', ${_js('Test GoogleBooks Key')});
        keyTest('#test_cv_apikey', 'cv_apikey', 'test_cvapi', ${_js('Test ComicVine Key')});
        keyTest('#test_gr_api', 'gr_api', 'test_grapi', ${_js('Test Goodreads Key')});
        keyTest('#test_lt_devkey', 'lt_devkey', 'test_ltapi', ${_js('Test LibraryThing Key')});
        keyTest('#test_ms_trans_id', 'ms_trans_id', 'test_msapi', ${_js('Test Microsoft Azure Key')});

        $('#test_grauth').click(function () {
            let gr_api = $.trim($("#gr_api").val());
            let gr_secret = $.trim($("#gr_secret").val());
            let oauth_token = $.trim($("#gr_oauth_token").val());
            let oauth_secret = $.trim($("#gr_oauth_secret").val());
            $.get("test_grauth", {'gr_api': gr_api, 'gr_secret': gr_secret, 'oauth_token': oauth_token, 'oauth_secret': oauth_secret},
                function (data) {
                    bootbox.dialog({
                        title: ${_js('GoodReads Auth')},
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
        });

        $('#grauth_step1').click(function () {
            let gr_api = $.trim($("#gr_api").val());
            let gr_secret = $.trim($("#gr_secret").val());
            $.get("grauth_step1", {'gr_api': gr_api, 'gr_secret': gr_secret},
                function (data) {
                if ( data.substr(0, 4) === 'http') { bootbox.dialog({
                        title: ${_js('GoodReads Auth')},
                        message: '<pre>' + ${_js('A new tab or page should open at GoodReads to authorise lazylibrarian. Follow the prompts, then go back to LazyLibrarian and request oAuth2')} + '\n' +
                            ${_js('If the page does not open, visit this link...')} + '\n' + data + '</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });  window.open(data);
                }
                else { bootbox.dialog({
                        title: ${_js('GoodReads Response')},
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                }
              })
        });

        $('#grauth_step2').click(function () {
            $.get("grauth_step2", {},
                function (data) { bootbox.dialog({
                        title: ${_js('GoodReads Confirm')},
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary',
                                callback: function(){ document.location.reload(); }
                            }
                        }
                    });
                })
        });


        $('#twitter_step1').click(function () {
            $('#testTwitter-result').html('');
            $.get("twitter_step1", function (data) {window.open(data); })
                .done(function () { $('#testTwitter-result').html('<b>' + ${_js('Step 1:')} + '</b> ' + ${_js('Confirm Authorization')}); });
        });

        $('#twitter_step2').click(function () {
            $('#testTwitter-result').html('');
            let twitter_key = $("#twitter_key").val();
            $.get("twitter_step2", {'key': twitter_key},
                function (data) { $('#testTwitter-result').html(data); });
        });

        $('#test_twitter').click(function () {
            $.get("test_twitter", {},
                function (data) {
                    bootbox.dialog({
                        title: ${_js('%(name)s Notifier')}.replace('%(name)s', 'Twitter'),
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
        });

        $('#test_boxcar').click(function () {
            let token = $.trim($("#boxcar_token").val());
            $.get("test_boxcar", {'token': token},
                function (data) {
                    bootbox.dialog({
                        title: ${_js('%(name)s Notifier')}.replace('%(name)s', 'Boxcar'),
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
        });

        $('#test_pushbullet').click(function () {
            let token = $.trim($("#pushbullet_token").val());
            let device = $.trim($("#pushbullet_deviceid").val());
            $.get("test_pushbullet", {'token': token, 'device': device},
                function (data) {
                    bootbox.dialog({
                        title: ${_js('%(name)s Notifier')}.replace('%(name)s', 'Pushbullet'),
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
            });

        $('#test_pushover').click(function () {
            let token = $.trim($("#pushover_apitoken").val());
            let keys = $.trim($("#pushover_keys").val());
            let priority = $.trim($("#pushover_priority").val());
            let device = $.trim($("#pushover_device").val());
            $.get("test_pushover", {'apitoken': token, 'keys': keys, 'priority': priority, 'device': device},
                function (data) {
                    bootbox.dialog({
                        title: ${_js('%(name)s Notifier')}.replace('%(name)s', 'Pushover'),
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
        });

        $('#test_prowl').click(function () {
            let apikey = $.trim($("#prowl_apikey").val());
            let priority = $.trim($("#prowl_priority").val());
            $.get("test_prowl", {'apikey': apikey, 'priority': priority},
                function (data) {
                    bootbox.dialog({
                        title: ${_js('%(name)s Notifier')}.replace('%(name)s', 'Prowl'),
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
        });

        $('#test_growl').click(function () {
            let host = $.trim($("#growl_host").val());
            let password = $.trim($("#growl_password").val());
            $.get("test_growl", {'host': host, 'password': password},
                function (data) {
                    bootbox.dialog({
                        title: ${_js('%(name)s Notifier')}.replace('%(name)s', 'Growl'),
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
        });

        $('#test_telegram').click(function () {
            let token = $.trim($("#telegram_token").val());
            let userid = $.trim($("#telegram_userid").val());
            $.get("test_telegram", {'token': token, 'userid': userid},
                function (data) {
                    bootbox.dialog({
                        title: ${_js('%(name)s Notifier')}.replace('%(name)s', 'Telegram'),
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
        });

        $('#test_slack').click(function () {
            let token = $.trim($("#slack_token").val());
            let url = $.trim($("#slack_url").val());
            $.get("test_slack", {'token': token, 'url': url},
                function (data) {
                    bootbox.dialog({
                        title: ${_js('%(name)s Notifier')}.replace('%(name)s', 'Slack'),
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
        });

        $('#test_custom').click(function () {
            let script = $.trim($("#custom_script").val());
            $.get("test_custom", {'script': script},
                function (data) {
                    bootbox.dialog({
                        title: ${_js('Custom Notifier')},
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
        });

        $('#test_email').click(function () {
            let tls = ($("#email_tls").prop('checked') === true) ? 'True' : 'False';
            let ssl = ($("#email_ssl").prop('checked') === true) ? 'True' : 'False';
            let sendfile = ($("#email_sendfile_ondownload").prop('checked') === true) ? 'True' : 'False';
            let emailfrom = $.trim($("#email_from").val());
            let emailto = $.trim($("#email_to").val());
            let server = $.trim($("#email_smtp_server").val());
            let user = $.trim($("#email_smtp_user").val());
            let password = $.trim($("#email_smtp_password").val());
            let port = $.trim($("#email_smtp_port").val());
            $.get("test_email", {'tls': tls, 'ssl': ssl, 'emailfrom': emailfrom, 'emailto': emailto, 'server': server, 'user': user, 'password': password, 'port': port, 'sendfile': sendfile},
                function (data) {
                    bootbox.dialog({
                        title: ${_js('%(name)s Notifier')}.replace('%(name)s', 'Email'),
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
        });

        $("#test_androidpn").click(function () {
            let androidpn_url = $.trim($("#androidpn_url").val());
            let androidpn_username = $.trim($("#androidpn_username").val());
            let androidpn_broadcast = ($("#androidpn_broadcast").prop('checked') === true) ? 'Y' : 'N';
            $.get("test_androidpn", {'url': androidpn_url, 'username': androidpn_username, 'broadcast': androidpn_broadcast},
                function (data) {
                    bootbox.dialog({
                        title: ${_js('%(name)s Notifier')}.replace('%(name)s', 'Android'),
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
        });

        $('#test_calibredb').click(function () {
            let prg = $.trim($("#imp_calibredb").val());
            $.get("test_calibredb", { 'prg': prg},
                function (data) {
                    bootbox.dialog({
                        title: 'CalibreDB',
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
        });
        $('#test_ebook_convert').click(function () {
            let prg = $.trim($("#ebook_convert").val());
            $.get("test_ebook_convert", { 'prg': prg},
                function (data) {
                    bootbox.dialog({
                        title: 'ebook-convert',
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
        });

        $('#test_ffmpeg').click(function () {
            let prg = $.trim($("#ffmpeg").val());
            $.get("test_ffmpeg", { 'prg': prg},
                function (data) {
                    bootbox.dialog({
                        title: 'FFMPEG',
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
        });

        $('#test_preprocessor').click(function () {
            let prg = $.trim($("#ext_preprocessor").val());
            $.get("test_preprocessor", { 'prg': prg},
                function (data) {
                    bootbox.dialog({
                        title: 'PreProcessor',
                        message: '<pre>'+data+'</pre>',
                        buttons: {
                            primary: {
                                label: ${_js('Close')},
                                className: 'btn-primary'
                            }
                        }
                    });
                });
        });

        $('#http_look').change(function() {
            if ($(this).val() === 'bookstrap') {
                $('#bookstrap_options').removeClass("hidden");
            } else {
                $('#bookstrap_options').addClass("hidden");
            }
        });

       $('#checkforupdates').on('click', function() {
            eraseCookie("ignoreUpdate");
            $("#myAlert").removeClass('hidden');
            $.get('check_for_updates', function(data) {
                $("#myAlert").addClass('hidden');
                bootbox.dialog({
                    title: ${_js('Check Version')},
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary',
                            callback: function(){ location.reload(); }
                        },
                    }
                });
            });
        });

       $('#generate_api').on('click', function() {
            $("#myAlert").removeClass('hidden');
            $.get('generate_api', function(data) {
                $("#myAlert").addClass('hidden');
                bootbox.dialog({
                    title: ${_js('Generate API')},
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary',
                            callback: function(){ location.reload(); }
                        },
                    }
                });
            });
        });

       $('#generate_ro_api').on('click', function() {
            $("#myAlert").removeClass('hidden');
            $.get('generate_ro_api', function(data) {
                $("#myAlert").addClass('hidden');
                bootbox.dialog({
                    title: ${_js('Generate Read-Only API')},
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary',
                            callback: function(){ location.reload(); }
                        },
                    }
                });
            });
        });

        // Refresh telemetry data when the page has loaded
        $('window').ready(function() {
            let send_config = $("#telemetry_send_config").prop("checked") ? 'True' : ''
            let send_usage = $("#telemetry_send_usage").prop("checked") ? 'True' : ''
            $.get('get_telemetry_data', {'send_config': send_config, 'send_usage': send_usage},
            function(data) {
                $("#telemetry_data").val(data)
            });
        });

        $('#telemetry_refresh').on('click', function() {
            let send_config = $("#telemetry_send_config").prop("checked") ? 'True' : ''
            let send_usage = $("#telemetry_send_usage").prop("checked") ? 'True' : ''
            $.get('get_telemetry_data', {'send_config': send_config, 'send_usage': send_usage},
            function(data) {
                $("#telemetry_data").val(data)
            });
        });

        $('#telemetry_reset').on('click', function() {
            let send_config = $("#telemetry_send_config").prop("checked") ? 'True' : ''
            let send_usage = $("#telemetry_send_usage").prop("checked") ? 'True' : ''
            $.get('reset_telemetry_usage_data', function() {});
            $.get('get_telemetry_data', {'send_config': send_config, 'send_usage': send_usage},
            function(data) {
                $("#telemetry_data").val(data)
            });
        });

        $('#test_telemetry_server').on('click', function() {
            let server = $.trim($("#telemetry_server").val());
            $.get('test_telemetry_server', {'server': server},
                function(data) {
                bootbox.dialog({
                    title: ${_js('Telemetry server connection')},
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary'
                        }
                    }
                });
            });
        });

        $('#telemetry_submit').on('click', function() {
            let server = $.trim($("#telemetry_server").val());
            let send_config = $("#telemetry_send_config").prop("checked") ? 'True' : ''
            let send_usage = $("#telemetry_send_usage").prop("checked") ? 'True' : ''
            $.get('submit_telemetry_data', {'server': server, 'send_config': send_config, 'send_usage': send_usage},
                function(data) {
                bootbox.dialog({
                    title: ${_js('Submitted telemetry data')},
                    message: '<pre>'+data+'</pre>',
                    buttons: {
                        primary: {
                            label: ${_js('Close')},
                            className: 'btn-primary',
                        },
                    }
                });
            });
        });

        $('#ol_api').on('click', function() {
            let status = $("#ol_api").prop("checked") ? 'True' : ''
            $.get('ol_api_changed', {'status': status},
            function(data) {
                location.reload();
            });
        });

        $('#dnb_api').on('click', function() {
            let status = $("#dnb_api").prop("checked") ? 'True' : ''
            $.get('dnb_api_changed', {'status': status},
            function(data) {
                location.reload();
            });
        });

        $('#bn_api').on('click', function() {
            let status = $("#bn_api").prop("checked") ? 'True' : ''
            $.get('bn_api_changed', {'status': status},
            function(data) {
                location.reload();
            });
        });

        $('#kb_api').on('click', function() {
            let status = $("#kb_api").prop("checked") ? 'True' : ''
            $.get('kb_api_changed', {'status': status},
            function(data) {
                location.reload();
            });
        });

        $('#bne_api').on('click', function() {
            let status = $("#bne_api").prop("checked") ? 'True' : ''
            $.get('bne_api_changed', {'status': status},
            function(data) {
                location.reload();
            });
        });

        $('#bnf_api').on('click', function() {
            let status = $("#bnf_api").prop("checked") ? 'True' : ''
            $.get('bnf_api_changed', {'status': status},
            function(data) {
                location.reload();
            });
        });

        $('#dbk_api').on('click', function() {
            let status = $("#dbk_api").prop("checked") ? 'True' : ''
            $.get('dbk_api_changed', {'status': status},
            function(data) {
                location.reload();
            });
        });

        $('#ran_api').on('click', function() {
            let status = $("#ran_api").prop("checked") ? 'True' : ''
            $.get('ran_api_changed', {'status': status},
            function(data) {
                location.reload();
            });
        });

        $('#hc_api').on('change', function() {
            let status = $("#hc_api").prop("checked") ? 'True' : ''
            $.get('hc_api_changed', {'status': status},
            function(data) {
                location.reload();
            });
        });

        $('#gr_api').on('change', function() {
            let apikey = $.trim($("#gr_api").val());
            $.get('gr_api_changed', {'gr_api': apikey},
            function(data) {
                location.reload();
            });
        });

        $('#gb_api').on('change', function() {
            let apikey = $.trim($("#gb_api").val());
            $.get('gb_api_changed', {'gb_api': apikey},
            function(data) {
                location.reload();
            });
        });

        $('#book_api').on('change', function() {
            let apikey = $.trim($("#book_api").val());
            $.get('book_api_changed', {'book_api': apikey},
            function(data) {
                location.reload();
            });
        });

        $("form #bookstrap_theme").on("change", function() {
            $("head #theme").attr("href", "https://maxcdn.bootstrapcdn.com/bootswatch/3.3.7/" + $(this).val() + "/bootstrap.min.css");
        });
    }

    function initLanguagePicker()
    {
        "use strict";
        // selected languages are numbered in the order they are saved in
        function numberLanguages() {
            $("#langpicker .langchip").removeAttr("data-order");
            $("#langpicker .langchip.btn-primary").each(function(index) {
                $(this).attr("data-order", index + 1);
            });
        }
        numberLanguages();

        // imp_preflang keeps the saved value until the user changes the picker,
        // so saving other settings doesn't rewrite the language list
        function updatePreflang() {
            numberLanguages();
            const codes = [];
            $("#langpicker .langchip.btn-primary").each(function() {
                codes.push(...String($(this).data("codes")).split(","));
            });
            const seen = new Set();
            const unique = codes.map(code => code.trim()).filter(code => {
                const key = code.toLowerCase();
                if (!code || seen.has(key)) {
                    return false;
                }
                seen.add(key);
                return true;
            });
            $("#imp_preflang").val(unique.join(", "));
            $(".searchlang").each(function() { updateSearchSummary($(this)); });
        }

        // turn a chip on or off, selected chips stay first in the order they were picked
        function toggleChip(chip) {
            const selected = !chip.hasClass("btn-primary");
            if (selected) {
                const last = chip.siblings(".langchip.btn-primary").last();
                if (last.length) {
                    chip.insertAfter(last);
                } else {
                    chip.prependTo(chip.parent());
                }
            }
            chip.toggleClass("btn-primary", selected).toggleClass("btn-default", !selected)
                .attr("aria-pressed", selected ? "true" : "false");
        }

        // delegated, so codes added below work like the other chips
        $("#langpicker").on("click", ".langchip", function() {
            toggleChip($(this));
            updatePreflang();
        });

        // What Annas Archive ('anna') or Z-Library ('zlib') search when they are automatic, as names,
        // matching anna_search_languages() and zlib_search_languages(). Empty means all languages.
        function autoLanguages(source) {
            const chips = $("#langpicker .langchip.btn-primary");
            const all = chips.filter(function() { return String($(this).data("codes")).toLowerCase() === "all"; });
            // All, Unknown and codes the picker doesn't know have no Z-Library name, they aren't
            // languages of either site
            const languages = chips.filter(function() { return $(this).data("zlib"); });
            // a language Annas Archive doesn't support searches all languages, so it isn't dropped
            const unsupported = source === "anna" && languages.filter(function() { return !$(this).data("anna"); }).length;
            if (all.length || unsupported) {
                return [];
            }
            return languages.map(function() { return $(this).text().trim(); }).get();
        }

        // The Annas Archive and Z-Library fields keep the saved value until their picker changes.
        // Empty is automatic (the Import languages), ANY is all languages, else what is picked.
        function updateSearchSummary(group) {
            const value = $(group.data("field")).val().trim();
            let text;
            if (!value) {
                const langs = autoLanguages(group.data("source"));
                text = group.data("auto").replace("%s", langs.length ? langs.join(", ") : group.data("all"));
            } else if (value.split(",").some(item => item.trim().toUpperCase() === "ANY")) {
                text = group.data("all");
            } else {
                const labels = group.find(".langchip.btn-primary").map(function() { return $(this).text().trim(); }).get();
                text = group.data("custom").replace("%s", labels.length ? labels.join(", ") : value);
            }
            group.find(".searchlang-text").text(text);
        }

        $(".searchlang").each(function() {
            const group = $(this);
            const field = $(group.data("field"));
            const chips = () => group.find(".langchip");
            function setValue(value) {
                field.val(value);
                updateSearchSummary(group);
            }
            group.find(".searchlang-change").on("click", function(e) {
                e.preventDefault();
                const editor = group.find(".searchlang-editor");
                editor.toggleClass("hidden");
                $(this).attr("aria-expanded", editor.hasClass("hidden") ? "false" : "true");
            });
            group.find(".langpicker").on("click", ".langchip", function() {
                toggleChip($(this));
                // no language picked is automatic again
                setValue(chips().filter(".btn-primary").map(function() { return $(this).data("value"); }).get().join(", "));
            });
            function clearChips() {
                chips().filter(".btn-primary").each(function() { toggleChip($(this)); });
            }
            group.find(".searchlang-any").on("click", function() {
                clearChips();
                setValue("ANY");
            });
            group.find(".searchlang-auto").on("click", function() {
                clearChips();
                setValue("");
                group.find(".searchlang-editor").addClass("hidden");
                group.find(".searchlang-change").attr("aria-expanded", "false");
            });
            updateSearchSummary(group);
        });

        // a code the picker doesn't know becomes a chip of its own, Enter must not submit the form
        $("#langpicker_add").on("keydown", function(e) {
            if (e.key !== "Enter") {
                return;
            }
            e.preventDefault();
            const code = $(this).val().replace(/,/g, " ").trim();
            $(this).val("");
            if (!code) {
                return;
            }
            const existing = $("#langpicker .langchip").filter(function() {
                return String($(this).data("codes")).split(",").some(item => item.trim().toLowerCase() === code.toLowerCase());
            });
            if (existing.length) {
                if (!existing.first().hasClass("btn-primary")) {
                    existing.first().removeClass("hidden").trigger("click");
                }
                return;
            }
            $("<button>", {type: "button", "class": "btn btn-default langchip", title: code, "aria-pressed": "false"})
                .attr({"data-codes": code, "data-anna": "", "data-zlib": ""}).text(code)
                .insertBefore($(this).parent()).trigger("click");
        });

        // GoogleBooks countries are sent as codes, show their names in the UI language, sorted by name
        try {
            const regions = new Intl.DisplayNames([document.documentElement.lang, "en"], {type: "region"});
            const select = $("#gb_country");
            const options = select.find("option").filter(function() { return this.value; });
            options.each(function() {
                $(this).text(regions.of(this.value) + " (" + this.value + ")");
            });
            options.sort((a, b) => a.text.localeCompare(b.text, document.documentElement.lang)).appendTo(select);
        } catch (e) {
            // older browsers keep the codes
        }

        // used by the import, search and month name language pickers
        $(".langpicker-more a").on("click", function(e) {
            e.preventDefault();
            const label = $(this).find("span");
            const more = $($(this).data("picker")).find(".langchip-more");
            const showing = $(this).find("i").hasClass("fa-chevron-down");
            // languages selected while expanded stay visible
            more.filter(showing ? "*" : ":not(.btn-primary)").toggleClass("hidden", !showing);
            const text = label.text();
            label.text($(this).data("less"));
            $(this).data("less", text);
            $(this).find("i").toggleClass("fa-chevron-down", !showing).toggleClass("fa-chevron-up", showing);
        });
    }

    function initMonthLanguagePicker()
    {
        "use strict";
        // Each language is in the month table twice, a column of long names then one of short names.
        // The Languages field shows it once, config_update() doubles it again.
        // The fields are read on every click, so hand edits to the table are kept.
        function readTable() {
            const table = [];
            for (let row = 0; row <= 12; row++) {
                table.push($("#month_" + row).val().split(",").map(item => item.trim()).filter(item => item));
            }
            if (table[0].length * 2 === table[1].length) {
                table[0] = table[0].flatMap(lang => [lang, lang]);
            }
            return table;
        }
        function writeTable(table) {
            const doubled = table[0].length === table[1].length;
            table.forEach((items, row) => {
                $("#month_" + row).val((row === 0 && doubled ? items.filter((item, idx) => idx % 2 === 0) : items).join(", "));
            });
        }
        // data-seasons is "name:month,name:month", the season fields are season_<month>
        function seasonNames(chip) {
            return (chip.attr("data-seasons") || "").split(",").filter(item => item).map(item => {
                const [name, month] = item.split(":");
                return {name: name, month: month};
            });
        }
        function seasonFields() {
            return $("#monthlangpicker").closest("form").find("input[id^='season_']");
        }
        function addSeasons(chip) {
            const present = new Set();
            seasonFields().each(function() {
                $(this).val().split(",").forEach(item => present.add(item.trim().toLowerCase()));
            });
            seasonNames(chip).forEach(season => {
                const field = $("#season_" + season.month);
                if (field.length && !present.has(season.name)) {
                    const current = field.val().trim();
                    field.val((current ? current + ", " : "") + season.name);
                    present.add(season.name);
                }
            });
        }
        function removeSeasons(chip) {
            // a name another switched on language uses too stays, e.g. winter is English, German and Dutch
            const kept = new Set();
            $("#monthlangpicker .langchip.btn-primary").not(chip).each(function() {
                seasonNames($(this)).forEach(season => kept.add(season.name));
            });
            const removed = new Set(seasonNames(chip).map(season => season.name).filter(name => !kept.has(name)));
            seasonFields().each(function() {
                const items = $(this).val().split(",").map(item => item.trim()).filter(item => item);
                $(this).val(items.filter(item => !removed.has(item.toLowerCase())).join(", "));
            });
        }

        // Issue, volume and magazine title words, author name suffixes, titles and joining words, articles,
        // audiobook words to reject and comic genres, each chip has them in data-<field id>
        const wordFields = ["issue_nouns", "volume_nouns", "mag_nouns", "name_postfix", "name_prefix", "name_definite",
            "multi_author_split", "reject_words", "comic_genres"];
        function chipWords(chip, field) {
            return (chip.attr("data-" + field) || "").split(",").filter(item => item);
        }
        function addWords(chip) {
            wordFields.forEach(field => {
                const input = $("#" + field);
                const items = input.val().split(",").map(item => item.trim()).filter(item => item);
                const present = new Set(items.map(item => item.toLowerCase()));
                chipWords(chip, field).forEach(word => {
                    if (!present.has(word)) {
                        items.push(word);
                        present.add(word);
                    }
                });
                input.val(items.join(", "));
            });
        }
        function removeWords(chip) {
            // a word another switched on language uses too stays, e.g. nr is German, Dutch and Polish
            wordFields.forEach(field => {
                const kept = new Set();
                $("#monthlangpicker .langchip.btn-primary").not(chip).each(function() {
                    chipWords($(this), field).forEach(word => kept.add(word));
                });
                const removed = new Set(chipWords(chip, field).filter(word => !kept.has(word)));
                const input = $("#" + field);
                const items = input.val().split(",").map(item => item.trim()).filter(item => item);
                input.val(items.filter(item => !removed.has(item.toLowerCase())).join(", "));
            });
        }

        $("#monthlangpicker .langchip").on("click", function() {
            const chip = $(this);
            const locale = String(chip.data("locale"));
            const selected = !chip.hasClass("btn-primary");
            const table = readTable();
            if (selected) {
                const long = chip.attr("data-long").split(",");
                const short = chip.attr("data-short").split(",");
                table[0].push(locale, locale);
                for (let month = 1; month <= 12; month++) {
                    table[month].push(long[month - 1], short[month - 1]);
                }
                $("#date_lang").append($("<option>").val(locale).attr("title", locale).text(chip.text().trim()));
                addSeasons(chip);
                addWords(chip);
                // keep selected languages in the order they are in the table
                const last = $("#monthlangpicker .langchip.btn-primary").last();
                if (last.length) {
                    chip.insertAfter(last);
                } else {
                    chip.prependTo("#monthlangpicker");
                }
            } else {
                if ($("#monthlangpicker .langchip.btn-primary").length < 2) {
                    return;
                }
                const lower = locale.toLowerCase();
                const keep = table[0].map((item, idx) => item.toLowerCase() === lower ? -1 : idx).filter(idx => idx >= 0);
                // remember the names as they were in the table, so switching back on restores them
                const first = table[0].findIndex(item => item.toLowerCase() === lower);
                if (first >= 0 && first + 1 < table[0].length) {
                    chip.attr("data-long", table.slice(1).map(items => items[first]).join(","));
                    chip.attr("data-short", table.slice(1).map(items => items[first + 1]).join(","));
                }
                for (let row = 0; row <= 12; row++) {
                    table[row] = keep.map(idx => table[row][idx]);
                }
                removeSeasons(chip);
                removeWords(chip);
                const dateLang = $("#date_lang");
                dateLang.find("option").filter(function() { return this.value.toLowerCase() === lower; }).remove();
                if (!dateLang.val()) {
                    dateLang.val(dateLang.find("option").first().val());
                }
            }
            writeTable(table);
            chip.toggleClass("btn-primary", selected).toggleClass("btn-default", !selected)
                .attr("aria-pressed", selected ? "true" : "false");
        });
    }
</script>
