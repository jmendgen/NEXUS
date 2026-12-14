sub init()
    m.top.backgroundColor = "0x1E1B17FF"
    m.top.backgroundURI = ""
    m.shell = m.top.findNode("shell")
    m.overlay = m.top.findNode("overlay")
    m.nav = m.top.findNode("nav")
    m.views = [m.top.findNode("home"), m.top.findNode("discover"), m.top.findNode("live"), m.top.findNode("nexustv"), m.top.findNode("trailers"), m.top.findNode("radio"), m.top.findNode("music"), m.top.findNode("settings"), m.top.findNode("games")]
    m.current = 0
    m.details = invalid
    m.player = invalid
    m.musicPlayer = invalid
    m.picker = invalid
    m.profile = invalid

    m.nav.observeField("selectedIndex", "onNavChange")
    m.nav.observeField("activate", "focusContent")
    for each v in m.views
        v.observeField("selected", "onItemSelected")
    end for

    ' Racing Years screensaver: after ScreensaverWaitSecs() seconds without a key press (every onKeyEvent pings)
    m.saver = invalid
    m.idle = CreateObject("roSGNode", "Timer")
    m.idle.repeat = false
    m.idle.observeField("fire", "onIdle")
    m.global.observeField("keyPing", "restartIdle")
    m.global.observeField("ssChanged", "restartIdle")
    restartIdle()

    m.splash = m.top.findNode("splash")
    m.splash.observeField("done", "onSplashDone")
    m.splash.setFocus(true)
end sub

sub onSplashDone()
    if m.splash = invalid then return
    m.top.removeChild(m.splash)
    m.splash = invalid
    if m.global.profilesOn = true then
        openPicker()                      ' profiles build: "Who's watching?" first
        return
    end if
    m.shell.visible = true
    m.views[0].callFunc("onShow", {})
    focusContent()
end sub

' ---------- profiles build
sub openPicker()
    if m.picker <> invalid then return
    m.picker = m.top.createChild("ProfilePicker")
    m.picker.tv = m.global.deviceId
    if m.profile <> invalid then
        m.picker.current = m.profile
    else
        sec = CreateObject("roRegistrySection", "nexus")          ' the profile open when the channel last closed
        m.picker.lastViewer = sec.Read("profileViewer")
        m.picker.lastKind = sec.Read("profileKind")
    end if
    m.picker.observeField("result", "onProfilePicked")
    m.picker.observeField("closed", "closePicker")
    m.picker.callFunc("start", {})
end sub

sub closePicker()
    if m.picker = invalid then return
    m.top.removeChild(m.picker)
    m.picker = invalid
    if m.profile <> invalid then
        m.nav.selectedIndex = m.current
        focusNav()
    end if
end sub

sub onProfilePicked(ev as Object)
    p = ev.getData()
    if p = invalid or p.viewer = invalid then return
    same = (m.profile <> invalid and m.profile.viewer = p.viewer)
    m.top.removeChild(m.picker)
    m.picker = invalid
    if same then
        m.profile = p                                ' it may have been renamed
        m.global.profileName = AnyToStr(p.name)
        if AnyToStr(p.id) <> "main" then m.global.viewerName = AnyToStr(p.name)
        nv = m.nav.profile
        m.nav.profile = { name: AnyToStr(p.name), kids: (AnyToStr(p.kind) = "kids"), color: nv.color }
        m.nav.selectedIndex = m.current
        focusNav()
        return
    end if
    m.profile = p
    kids = (AnyToStr(p.kind) = "kids")
    sec = CreateObject("roRegistrySection", "nexus")
    sec.Write("profileViewer", AnyToStr(p.viewer))
    sec.Write("profileKind", AnyToStr(p.kind))
    sec.Flush()
    m.global.viewerId = AnyToStr(p.viewer)
    if AnyToStr(p.id) = "main" then m.global.viewerName = m.global.deviceName else m.global.viewerName = AnyToStr(p.name)
    m.global.profileId = AnyToStr(p.id)
    m.global.profileKind = AnyToStr(p.kind)
    m.global.profileName = AnyToStr(p.name)
    m.global.profileAvatar = AnyToStr(p.avatar)
    colors = { fox: "0xD9822BFF", owl: "0x46637FFF", bear: "0xB4553CFF", otter: "0x7A7A52FF", lynx: "0xC8A45CFF",
               heron: "0x5E8C8AFF", whale: "0x3D5A99FF", hare: "0x9A6FB0FF" }
    col = colors[AnyToStr(p.avatar)]
    if col = invalid then col = "0xC8A45CFF"
    bg = "0x1E1B17FF"
    if kids then bg = "0x172330FF"                 ' Kids: a brighter, bluer room
    m.top.backgroundColor = bg
    m.top.findNode("bg").color = bg
    recreateViews()                                ' every screen reloads for the new profile
    m.nav.profile = { name: AnyToStr(p.name), kids: kids, color: col }
    m.current = 0
    m.nav.selectedIndex = 0
    m.shell.visible = true
    onNavChange()
    focusContent()
end sub

' Fresh copies of every screen, so nothing cached for the previous profile shows (guides, rows, My List).
sub recreateViews()
    holder = m.top.findNode("content")
    for i = 0 to m.views.Count() - 1
        old = m.views[i]
        n = CreateObject("roSGNode", old.subtype())
        n.id = old.id
        if old.id = "nexustv" then
            n.setFields({ api: old.api, section: old.section, accent: old.accent, subtitle: old.subtitle })
        end if
        n.visible = (i = 0)
        n.observeField("selected", "onItemSelected")
        holder.replaceChild(n, i)
        m.views[i] = n
    end for
end sub

sub onNavChange()
    idx = m.nav.selectedIndex
    if idx >= m.views.Count() then return          ' the profile row: OK opens the picker
    for i = 0 to m.views.Count() - 1
        m.views[i].visible = (i = idx)
    end for
    m.current = idx
    m.views[idx].callFunc("onShow", {})
    markScreen()
end sub

' Which screen is up, for the device heartbeat (CPU / memory per screen on the CDN Monitor tab)
sub markScreen()
    names = ["Home", "Discover", "Live", "Nexus TV", "Trailer+", "Radio", "Music", "Settings", "Games"]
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
    if m.nav.selectedIndex >= m.views.Count() then          ' profile row
        openPicker()
        return
    end if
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

' ---------- screensaver
sub restartIdle()
    m.idle.control = "stop"
    if not ScreensaverOn() or m.saver <> invalid then return
    m.idle.duration = ScreensaverWaitSecs()
    m.idle.control = "start"
end sub

' video (and the intro) keeps the screen as it is; radio and music keep playing under the screensaver
function busyPlaying() as Boolean
    return (m.splash <> invalid or m.player <> invalid)
end function

sub onIdle()
    if m.saver <> invalid or not ScreensaverOn() then return
    if busyPlaying() then
        restartIdle()
        return
    end if
    m.saverFocus = focusedLeaf(m.top)
    m.saver = m.top.createChild("ScreensaverView")      ' above everything, the splash and picker included
    m.saver.photoSet = ScreensaverSet()
    m.saver.observeField("closed", "closeSaver")
    m.saver.setFocus(true)
    m.saver.callFunc("start", {})
end sub

sub closeSaver()
    if m.saver = invalid then return
    m.saver.callFunc("stopShow", {})
    m.top.removeChild(m.saver)
    m.saver = invalid
    if m.saverFocus <> invalid then
        m.saverFocus.setFocus(true)
    else
        focusContent()
    end if
    m.saverFocus = invalid
    restartIdle()
end sub

' the node that has the remote's focus right now, so it gets it back when the screensaver closes
function focusedLeaf(n as Object) as Object
    for i = 1 to 40
        c = n.focusedChild
        if c = invalid or c.isSameNode(n) then return n
        n = c
    end for
    return n
end function

function onKeyEvent(key as String, press as Boolean) as Boolean
    KeyPing()
    if not press then return false
    if m.picker <> invalid then return (key <> "back")      ' BACK at start-up leaves the channel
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
