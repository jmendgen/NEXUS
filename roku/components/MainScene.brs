sub init()
    m.top.backgroundColor = "0x1E1B17FF"
    m.top.backgroundURI = ""
    m.shell = m.top.findNode("shell")
    m.overlay = m.top.findNode("overlay")
    m.nav = m.top.findNode("nav")
    m.views = [m.top.findNode("home"), m.top.findNode("discover"), m.top.findNode("live"), m.top.findNode("trailers"), m.top.findNode("nexustv"), m.top.findNode("radio"), m.top.findNode("music"), m.top.findNode("settings")]
    m.current = 0
    m.details = invalid
    m.player = invalid
    m.musicPlayer = invalid

    m.nav.observeField("selectedIndex", "onNavChange")
    m.nav.observeField("activate", "focusContent")
    for each v in m.views
        v.observeField("selected", "onItemSelected")
    end for

    m.splash = m.top.findNode("splash")
    m.splash.observeField("done", "onSplashDone")
    m.splash.setFocus(true)
end sub

sub onSplashDone()
    if m.splash = invalid then return
    m.top.removeChild(m.splash)
    m.splash = invalid
    m.shell.visible = true
    m.views[0].callFunc("onShow", {})
    focusContent()
end sub

sub onNavChange()
    idx = m.nav.selectedIndex
    for i = 0 to m.views.Count() - 1
        m.views[i].visible = (i = idx)
    end for
    m.current = idx
    m.views[idx].callFunc("onShow", {})
    markScreen()
end sub

' Which screen is up, for the device heartbeat (CPU / memory per screen on the CDN Monitor tab)
sub markScreen()
    names = ["Home", "Discover", "Live", "Trailer+", "Nexus TV", "Radio", "Music", "Settings"]
    n = names[m.current]
    if m.player <> invalid then
        n = "Player"
    else if m.musicPlayer <> invalid then
        n = "Music player"
    else if m.details <> invalid then
        n = "Details"
    end if
    m.global.screenName = n
end sub

sub focusContent()
    m.nav.active = false
    m.views[m.current].callFunc("focusIn", {})
end sub

sub focusNav()
    m.nav.active = true
    m.nav.setFocus(true)
end sub

sub onItemSelected(ev as Object)
    it = ev.getData()
    if it = invalid or it.id = invalid then return
    if it.type = "live" then
        openPlayer({ mode: "live", liveId: it.id, title: AnyToStr(it.title) })
    else if it.type = "music" then
        openMusic(it.show)
    else if it.type = "fast" then
        openPlayer({ mode: "fast", channelId: it.id, channels: it.channels, index: it.index, title: AnyToStr(it.title),
                     api: it.api, section: it.section, startItem: it.startItem })
    else
        openDetails(it)
    end if
end sub

sub openMusic(show as Object)
    if m.musicPlayer <> invalid then return
    m.musicPlayer = m.overlay.createChild("MusicPlayer")
    m.musicPlayer.observeField("closed", "closeMusic")
    m.musicPlayer.show = show
    markScreen()
end sub

sub closeMusic()
    if m.musicPlayer = invalid then return
    m.overlay.removeChild(m.musicPlayer)
    m.musicPlayer = invalid
    markScreen()
    focusContent()
end sub

sub openDetails(it as Object)
    if m.details = invalid then
        m.details = m.overlay.createChild("DetailsView")
        m.details.observeField("play", "onPlayRequest")
        m.details.observeField("close", "closeDetails")
    end if
    m.details.item = it
    m.details.callFunc("focusIn", {})
    markScreen()
end sub

sub closeDetails()
    if m.details = invalid then return
    m.overlay.removeChild(m.details)
    m.details = invalid
    markScreen()
    m.views[m.current].callFunc("onShow", { refresh: true })
    focusContent()
end sub

sub onPlayRequest(ev as Object)
    openPlayer(ev.getData())
end sub

sub openPlayer(req as Object)
    if m.player <> invalid then return
    m.player = m.overlay.createChild("PlayerView")
    m.player.observeField("closed", "closePlayer")
    m.player.setFocus(true)
    m.player.request = req
    markScreen()
end sub

sub closePlayer()
    if m.player = invalid then return
    m.overlay.removeChild(m.player)
    m.player = invalid
    markScreen()
    if m.details <> invalid then
        m.details.callFunc("refreshProgress", {})
        m.details.callFunc("focusIn", {})
    else
        m.views[m.current].callFunc("onShow", { refresh: true })
        focusContent()
    end if
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if m.splash <> invalid or m.player <> invalid or m.musicPlayer <> invalid then return true
    if m.details <> invalid then
        if key = "back" then closeDetails()
        return true
    end if
    if key = "left" and not m.nav.active then
        focusNav()
        return true
    end if
    if key = "right" and m.nav.active then
        focusContent()
        return true
    end if
    if key = "back" then
        if not m.nav.active then
            focusNav()
            return true
        end if
        return false        ' back on the side nav exits the channel
    end if
    return false
end function
