' NEXUS player
'   VOD : GET /api/playback/:id  ->  { url, ads: { preroll: [...], midrolls: [{offset, ads}] } }
'         plays the pre-roll pod, then the title; when playback crosses a mid-roll offset the
'         current position is stored, the ad pod plays, and the title resumes where it left off.
'   Live: GET /api/live/:id -> { url } (Kick HLS, direct or relayed by the CDN)
sub init()
    m.video = m.top.findNode("video")
    m.adBox = m.top.findNode("adBox")
    m.adLabel = m.top.findNode("adLabel")
    m.adName = m.top.findNode("adName")
    m.skipBox = m.top.findNode("skipBox")
    m.skipLabel = m.top.findNode("skipLabel")
    m.skipEdge = m.top.findNode("skipEdge")
    SetFont(m.skipLabel, 17, true)
    m.adSkipAfter = 0
    m.adQuart = 0
    m.pipSkipAfter = 0
    m.pipQuart = 0
    m.msg = m.top.findNode("msg")
    m.liveBadge = m.top.findNode("liveBadge")
    SetFont(m.adLabel, 17, true)
    SetFont(m.adName, 15)
    SetFont(m.msg, 22)
    SetFont(m.top.findNode("liveText"), 13, true)
    SetFont(m.top.findNode("liveName"), 17, true)
    m.video.notificationInterval = 0.2
    m.subBox = m.top.findNode("subBox")
    m.subBg = m.top.findNode("subBg")
    m.subText = m.top.findNode("subText")
    m.subShadow = m.top.findNode("subShadow")
    SetFont(m.subText, 26, true)
    SetFont(m.subShadow, 26, true)
    m.toast = m.top.findNode("toast")
    m.toastText = m.top.findNode("toastText")
    SetFont(m.toastText, 15, true)
    m.toastTimer = m.top.findNode("toastTimer")
    m.toastTimer.observeField("fire", "hideToast")
    m.static = m.top.findNode("static")
    m.noiseA = m.top.findNode("noiseA")
    m.noiseB = m.top.findNode("noiseB")
    m.rollBand = m.top.findNode("rollBand")
    m.rollDark = m.top.findNode("rollDark")
    m.tearLine = m.top.findNode("tearLine")
    m.rollY = 0
    m.staticTimer = m.top.findNode("staticTimer")
    m.staticTimer.observeField("fire", "onStaticTick")
    m.staticCh = m.top.findNode("staticCh")
    SetFont(m.staticCh, 44, true)
    m.banner = m.top.findNode("banner")
    SetFont(m.top.findNode("bnNum"), 54, true)
    SetFont(m.top.findNode("bnName"), 15, true)
    SetFont(m.top.findNode("bnNow"), 28, true)
    SetFont(m.top.findNode("bnTime"), 17, true)
    SetFont(m.top.findNode("bnNext"), 16)
    SetFont(m.top.findNode("bnHint"), 12, true)
    SetFont(m.top.findNode("bnLive"), 13, true)
    m.bannerTimer = m.top.findNode("bannerTimer")
    m.bannerTimer.observeField("fire", "hideBanner")
    m.pip = m.top.findNode("pip")
    m.pipClip = m.top.findNode("pipClip")
    m.pipSheets = m.top.findNode("pipSheets")
    m.pipSlots = {}
    m.pipOld = []
    m.pipCount = m.top.findNode("pipCount")
    m.pipName = m.top.findNode("pipName")
    SetFont(m.pipCount, 14, true)
    SetFont(m.pipName, 13)
    m.pipTimer = m.top.findNode("pipTimer")
    m.pipTimer.observeField("fire", "onPipTick")
    m.pipActive = false
    m.adFormat = "break"
    m.trailerCounted = -1
    m.pipSize = 25
    m.subBottom = 650
    m.statsPanel = m.top.findNode("stats")
    m.statsKeys = m.top.findNode("statsKeys")
    m.statsVals = m.top.findNode("statsVals")
    m.perf = invalid
    SetFont(m.top.findNode("statsHead"), 13, true)
    SetFont(m.statsKeys, 14, true)
    SetFont(m.statsVals, 14)
    SetFont(m.top.findNode("sparkHead"), 11, true)
    m.statsTimer = m.top.findNode("statsTimer")
    m.statsTimer.observeField("fire", "onStatsTick")
    m.statsOn = false
    m.statsClock = CreateObject("roTimespan")
    m.rebuffers = 0
    m.stallMs = 0
    m.stallStart = -1
    m.ttff = -1
    m.playStartMs = 0
    m.adsServed = 0
    m.cdnStream = invalid
    m.cdnHlsEnd = -1
    m.cdnLevelH = 0
    m.pingMs = -1
    m.statsTick = 0
    m.sparkVals = []
    m.sparkBars = []
    sp = m.top.findNode("spark")
    for i = 0 to 59
        r = sp.createChild("Rectangle")
        r.translation = [i * 9, -1]
        r.width = 6
        r.height = 1
        r.color = "0xC8A45CFF"
        m.sparkBars.Push(r)
    end for
    m.subTracks = []
    m.subIndex = -1
    m.cues = []
    m.cueShown = -1
    m.video.observeField("state", "onState")
    m.video.observeField("position", "onPosition")
    ' Nexus TV / Retro TV: a tuned programme first shows its opening frame (muted), then jumps to the scheduled point
    m.openTimer = CreateObject("roSGNode", "Timer")
    m.openTimer.duration = 1.5
    m.openTimer.repeat = false
    m.openTimer.observeField("fire", "endOpening")
    m.opening = false
    ' network: every downloaded HLS segment (size, download time, level) -> buffer ahead + Wi-Fi telemetry
    m.video.observeField("downloadedSegment", "onSegment")
    m.netTimer = m.top.findNode("netTimer")
    m.netTimer.observeField("fire", "sendTelemetry")
    m.di = CreateObject("roDeviceInfo")
    resetNet()
    m.mode = "idle"
    ' Kick chat
    m.chat = m.top.findNode("chat")
    m.chatMsgs = m.top.findNode("chatMsgs")
    m.chatNote = m.top.findNode("chatNote")
    m.chatTimer = m.top.findNode("chatTimer")
    m.chatTimer.observeField("fire", "pollChat")
    SetFont(m.top.findNode("chatHead"), 16, true)
    SetFont(m.chatNote, 14)
    SetFont(m.top.findNode("chatHint"), 14)
    resetChat()
    m.tasks = []
    m.midrolls = []
    m.lastSaved = 0
    m.resumeAt = 0
    m.contentStarted = false
    ' scrubbing previews + up next
    m.scrub = m.top.findNode("scrub")
    m.scrubThumb = m.top.findNode("scrubThumb")
    m.scrubThumbBox = m.top.findNode("scrubThumbBox")
    SetFont(m.top.findNode("scrubTime"), 15, true)
    SetFont(m.top.findNode("scrubTitle"), 20, true)
    SetFont(m.top.findNode("scrubPos"), 15, true)
    SetFont(m.top.findNode("scrubDur"), 15, true)
    SetFont(m.top.findNode("scrubHint"), 12, true)
    SetFont(m.top.findNode("scrubEnds"), 15, true)
    m.scrubTimer = m.top.findNode("scrubTimer")
    m.scrubTimer.observeField("fire", "onScrubIdle")
    m.scrubbing = false
    m.scrubClock = CreateObject("roTimespan")
    m.scrubHoldTimer = m.top.findNode("scrubHoldTimer")
    m.scrubHoldTimer.observeField("fire", "onScrubHold")
    m.holdKey = ""
    m.scrubRun = 0
    m.upNext = m.top.findNode("upNext")
    SetFont(m.top.findNode("unKicker"), 13, true)
    SetFont(m.top.findNode("unLabel"), 18, true)
    SetFont(m.top.findNode("unCount"), 18, true)
    SetFont(m.top.findNode("unHint"), 12, true)
    m.upNextTimer = m.top.findNode("upNextTimer")
    m.upNextTimer.observeField("fire", "onUpNextTick")
    resetUpNext()
end sub

sub onRequest()
    m.req = m.top.request
    m.lastReported = 0
    m.reportedDone = false
    resetUpNext()
    hideScrub()
    resetChat()
    showMsg("Loading…")
    if m.req.mode = "fast" then
        m.fastChannels = m.req.channels
        m.fastIndex = Int(AnyToNum(m.req.index))
        if m.fastChannels = invalid then m.fastChannels = [m.req.channelId]
        tuneFast(false)
    else if m.req.mode = "live" then
        lq = {}
        if m.global.profilesOn = true then lq.viewer = AnyToStr(m.global.viewerId)
        m.tasks.Push(ApiGet("/api/live/" + m.req.liveId, "onLiveInfo", lq))
    else
        q = { viewer: m.global.viewerId }
        if AnyToStr(m.req.episodeId) <> "" then q.episode = m.req.episodeId
        if m.global.compatAudio = true then q.compat = "1"     ' AAC copy of Dolby-only titles (simulator)
        m.tasks.Push(ApiGet("/api/playback/" + m.req.id, "onPlayback", q))
    end if
end sub

' ---------------------------------------------------------------- live
sub onLiveInfo(ev as Object)
    r = ev.getData()
    if r = invalid or r.error <> invalid or AnyToStr(r.url) = "" then
        why = "stream offline"
        if r <> invalid and r.error <> invalid then why = r.error
        if r <> invalid and AnyToStr(r.note) <> "" then why = r.note
        showMsg("This live stream is unavailable." + Chr(10) + why + Chr(10) + Chr(10) + "Press BACK to return.")
        return
    end if
    m.mode = "live"
    c = CreateObject("roSGNode", "ContentNode")
    c.url = r.url
    c.streamFormat = "hls"
    c.live = true
    c.title = AnyToStr(r.name) + "  ·  LIVE"
    m.liveBadge.visible = true
    name = AnyToStr(r.name)
    if AnyToStr(r.streamTitle) <> "" then name = name + "  ·  " + r.streamTitle
    if r.fallback = true then
        m.top.findNode("liveText").text = "TEST"
        name = name + "  (Kick offline: fallback test stream)"
    end if
    m.top.findNode("liveName").text = name
    m.video.enableTrickPlay = false
    playNode(c)
    if AnyToStr(r.source) = "kick" then startChat()
end sub

' ---------------------------------------------------------------- Kick chat
sub resetChat()
    m.chatTimer.control = "stop"
    m.chatOn = false            ' panel shown
    m.chatAvail = false         ' the CDN can deliver chat for this stream
    m.chatWant = true           ' the viewer hasn't hidden it
    m.chatSeq = 0
    m.chatTask = invalid
    m.chatLines = []
    m.chatNoteText = ""
    m.chatMsgs.removeChildrenIndex(m.chatMsgs.getChildCount(), 0)
    m.chatNote.text = ""
    setChatVisible(false)
end sub

sub startChat()
    m.chatAvail = true
    IconLine("chatHint", m.top.findNode("chatHint"), ["@asterisk", "HIDE CHAT"], 14, false, "left")
    setChatVisible(true)
    pollChat()
    m.chatTimer.control = "start"
end sub

sub setChatVisible(on as Boolean)
    m.chatOn = on
    m.chat.visible = on
    if on then
        m.video.width = 960
        m.video.height = 540
        m.video.translation = [0, 90]
    else
        m.video.width = 1280
        m.video.height = 720
        m.video.translation = [0, 0]
    end if
end sub

sub toggleChat()
    if not m.chatAvail then
        t = m.chatNoteText
        if t = "" then t = "This stream has no chat."
        showToast(t)
        return
    end if
    m.chatWant = not m.chatOn
    setChatVisible(m.chatWant)
end sub

sub pollChat()
    if m.chatTask <> invalid or m.req = invalid or m.req.mode <> "live" then return
    m.chatTask = ApiGet("/api/live/chat/" + m.req.liveId, "onChat", { since: AnyToStr(m.chatSeq) })
end sub

sub onChat(ev as Object)
    m.chatTask = invalid
    r = ev.getData()
    if m.mode <> "live" or r = invalid or r.status = invalid then return
    st = AnyToStr(r.status)
    m.chatNoteText = AnyToStr(r.note)
    if st = "none" or st = "setup" then
        ' nothing to show here: give the picture the whole screen, keep ✱ explaining why
        m.chatTimer.control = "stop"
        m.chatAvail = false
        setChatVisible(false)
        return
    end if
    m.chatNote.text = m.chatNoteText
    m.chatSeq = Int(AnyToNum(r.seq))
    if r.messages = invalid or r.messages.Count() = 0 then return
    for each msg in r.messages
        m.chatLines.Push(msg)
    end for
    while m.chatLines.Count() > 30
        m.chatLines.Shift()
    end while
    renderChat()
end sub

function chatColor(hex as String) as String
    ' Kick sends "#RRGGBB"; the label takes "0xRRGGBBAA". Too-dark names fall back to the NEXUS ochre.
    h = UCase(hex.Replace("#", ""))
    if Len(h) <> 6 then return "0xC8A45CFF"
    digits = "0123456789ABCDEF"
    sum = 0
    for i = 0 to 4 step 2
        hi = Instr(1, digits, Mid(h, i + 1, 1)) - 1
        lo = Instr(1, digits, Mid(h, i + 2, 1)) - 1
        if hi < 0 or lo < 0 then return "0xC8A45CFF"
        sum = sum + hi * 16 + lo
    end for
    if sum < 220 then return "0xC8A45CFF"
    return "0x" + h + "FF"
end function

sub renderChat()
    cbox = m.chatMsgs
    cbox.removeChildrenIndex(cbox.getChildCount(), 0)
    top = 96
    if m.chatNote.text <> "" then top = 120
    y = 652
    i = m.chatLines.Count() - 1
    while i >= 0 and y > top
        msg = m.chatLines[i]
        tx = cbox.createChild("Label")
        SetFont(tx, 15)
        tx.width = 284
        tx.wrap = true
        tx.maxLines = 4
        tx.color = &hE8DFCFFF
        tx.text = AnyToStr(msg.text)
        th = tx.boundingRect().height
        if th <= 0 then th = 20 * (1 + Int(Len(tx.text) / 34))
        nm = cbox.createChild("Label")
        SetFont(nm, 13, true)
        nm.width = 284
        nm.color = chatColor(AnyToStr(msg.color))
        who = AnyToStr(msg.user)
        if msg.badges <> invalid then
            for each bd in msg.badges
                if bd = "moderator" then who = who + "  · MOD"
                if bd = "broadcaster" then who = who + "  · HOST"
            end for
        end if
        nm.text = who
        nh = nm.boundingRect().height
        if nh <= 0 then nh = 17
        y = y - th - nh - 10
        if y < top then
            cbox.removeChild(tx)
            cbox.removeChild(nm)
        else
            nm.translation = [20, y]
            tx.translation = [20, y + nh + 1]
        end if
        i = i - 1
    end while
end sub

' ---------------------------------------------------------------- vod + ads
sub onPlayback(ev as Object)
    r = ev.getData()
    if r = invalid or r.error <> invalid then
        why = "unknown error"
        if r <> invalid then why = AnyToStr(r.error)
        showMsg("Playback error: " + why + Chr(10) + "Press BACK to return.")
        return
    end if
    m.pb = r
    m.resumeAt = AnyToNum(m.req.position)
    if r.subtitles <> invalid then m.subTracks = r.subtitles
    if SubsEnabled() and m.subTracks.Count() > 0 then selectSubtitle(preferredTrack())
    m.midrolls = []
    m.pendingPreroll = invalid
    ads = r.ads
    if ads <> invalid and ads.format <> invalid then m.adFormat = ads.format
    if ads <> invalid and ads.pipSize <> invalid then m.pipSize = AnyToNum(ads.pipSize)
    if ads <> invalid and ads.enabled = true then
        if m.adFormat = "pip" and ads.preroll <> invalid and ads.preroll.Count() > 0 then
            ' PIP: the "pre-roll" appears a few seconds into the title instead of before it
            m.midrolls.Push({ offset: m.resumeAt + 4, ads: ads.preroll, done: false, format: "pip" })
            ads.preroll = []
        end if
        if ads.midrolls <> invalid then
            for each b in ads.midrolls
                ' skip breaks that lie before the resume point
                ' each break says how it plays ("pip" or "break"); format "both" mixes them in one title
                bf = m.adFormat
                if b.format <> invalid then bf = AnyToStr(b.format)
                if AnyToNum(b.offset) > m.resumeAt + 1 then m.midrolls.Push({ offset: AnyToNum(b.offset), ads: b.ads, done: false, format: bf })
            end for
        end if
        if ads.preroll <> invalid and ads.preroll.Count() > 0 then m.pendingPreroll = ads.preroll
    end if
    ' the NEXUS sting (a 3.2 s logo ident, shipped in the package) plays first, then the pre-roll, then the title
    if StingEnabled() and m.req.noSting <> true then
        playSting()
    else
        afterSting()
    end if
end sub

sub playSting()
    m.mode = "sting"
    c = CreateObject("roSGNode", "ContentNode")
    c.url = "pkg:/data/sting.mp4"
    c.streamFormat = "mp4"
    m.video.enableTrickPlay = false
    showMsg("")
    playNode(c)
    m.video.enableUI = false                  ' no progress bar, spinner or loading bar over the sting
    if m.video.bufferingBar <> invalid then m.video.bufferingBar.visible = false
    if m.video.retrievingBar <> invalid then m.video.retrievingBar.visible = false
end sub

sub afterSting()
    if m.video.retrievingBar <> invalid then m.video.retrievingBar.visible = true
    pod = m.pendingPreroll
    m.pendingPreroll = invalid
    if pod <> invalid then
        startAdPod(pod)
    else
        playContent(m.resumeAt)
    end if
end sub

sub startAdPod(pod as Object)
    m.mode = "ad"
    m.pod = pod
    m.podIndex = 0
    playCurrentAd()
end sub

sub playCurrentAd()
    if m.podIndex >= m.pod.Count() then
        m.adBox.visible = false
        m.adName.visible = false
        m.skipBox.visible = false
        if m.req.mode = "fast" then
            playContent(fastPosition())      ' stay "live": skip ahead by the time the ads took
        else
            playContent(m.resumeAt)
        end if
        return
    end if
    ad = m.pod[m.podIndex]
    m.adStarted = false
    c = CreateObject("roSGNode", "ContentNode")
    c.url = ad.url
    c.streamFormat = AnyToStr(ad.streamFormat)
    if c.streamFormat = "" then c.streamFormat = "mp4"
    c.title = "Advertisement"
    m.video.enableTrickPlay = false
    m.adBox.visible = true
    m.adName.visible = true
    hideSub()
    m.adName.text = "Advertisement  ·  " + AnyToStr(ad.name)
    m.adSkipAfter = AnyToNum(ad.skipAfter)
    m.adQuart = 0
    m.skipBox.translation = [1004, 608]
    m.skipBox.visible = (m.adSkipAfter > 0)
    updateAdLabel(0)
    updateSkip(0)
    playNode(c)
end sub

' Skippable ads: countdown until the skip point, then OK skips (the CDN learns from when viewers skip)
sub updateSkip(atPos as Dynamic)
    if m.adSkipAfter <= 0 then return
    showSkipState(m.adSkipAfter - atPos)
end sub

sub showSkipState(wait as Dynamic)
    if wait > 0 then
        m.skipLabel.text = "Skip in " + AnyToStr(Int(wait + 0.99))
        m.skipEdge.color = "0x6E6A62FF"
    else
        m.skipLabel.text = "Skip ad   ›   OK"
        m.skipEdge.color = "0xC8A45CFF"
    end if
end sub

sub skipAd()
    track("skip", m.video.position)
    m.skipBox.visible = false
    m.podIndex = m.podIndex + 1
    playCurrentAd()
end sub

' quartile events (25 / 50 / 75 %) for one ad, given how far it has played
function nextQuartile(done as Integer, atPos as Dynamic, dur as Dynamic) as Integer
    if dur <= 0 then return done
    names = ["firstQuartile", "midpoint", "thirdQuartile"]
    if done < 3 and atPos >= dur * (done + 1) / 4 then
        m.quartEvent = names[done]
        return done + 1
    end if
    return done
end function

sub updateAdLabel(atPos as Dynamic)
    ad = m.pod[m.podIndex]
    remain = AnyToNum(ad.duration) - atPos
    if remain < 0 then remain = 0
    m.adLabel.text = "AD " + AnyToStr(m.podIndex + 1) + " OF " + AnyToStr(m.pod.Count()) + "   ·   " + FmtTime(remain + 0.99)
end sub

sub playContent(atPos as Dynamic)
    m.mode = "content"
    m.adBox.visible = false
    m.adName.visible = false
    m.skipBox.visible = false
    m.seekTarget = AnyToNum(atPos)
    m.contentStarted = false
    m.startCheck = false
    c = CreateObject("roSGNode", "ContentNode")
    c.url = m.pb.url
    c.streamFormat = AnyToStr(m.pb.streamFormat)
    c.title = AnyToStr(m.pb.title)
    ' adaptive ladder: let Roku move between 1080p / 720p / 480p / 360p as the Wi-Fi speed changes
    if c.streamFormat = "hls" then c.SwitchingStrategy = "full-adaptation"
    m.opening = (m.req.mode = "fast" and m.seekTarget > 10 and m.pb.live <> true)
    if m.opening then
        m.video.mute = true                       ' the opening frame is a silent preview
    else if m.seekTarget > 1 then
        c.playStart = Int(m.seekTarget)
    end if
    if m.pb.live = true then c.live = true
    m.video.enableTrickPlay = false        ' NEXUS draws its own scrub bar with thumbnail previews
    m.video.trickPlayBarVisibilityAuto = false
    showMsg("")
    playNode(c)
end sub

sub playNode(c as Object)
    m.openTimer.control = "stop"
    if m.mode <> "content" then m.opening = false
    if not m.opening then
        m.video.mute = false
        if m.video.bufferingBar <> invalid then m.video.bufferingBar.visible = true
    end if
    m.playStartMs = m.statsClock.TotalMilliseconds()
    m.stallStart = -1
    m.bufEnd = -1
    m.lastSegH = 0
    m.cdnLevelH = 0
    m.netTimer.control = "start"
    m.video.control = "stop"
    m.video.enableUI = true             ' (switched off while the NEXUS seek / pause bar is up)
    m.barHold = false
    m.video.content = c
    m.video.setFocus(true)
    m.video.control = "play"
end sub

sub onState()
    s = m.video.state
    if s = "paused" and m.pipActive then m.pipTimer.control = "stop"
    if s = "buffering" and m.mode = "content" and m.contentStarted then
        m.rebuffers = m.rebuffers + 1                  ' a stall after playback had started
        m.stallStart = m.statsClock.TotalMilliseconds()
    end if
    if s = "playing" and m.stallStart >= 0 then
        m.stallMs = m.stallMs + (m.statsClock.TotalMilliseconds() - m.stallStart)
        m.stallStart = -1
    end if
    if s = "playing" and m.ttff < 0 and (m.mode = "content" or m.mode = "live") then m.ttff = m.statsClock.TotalMilliseconds() - m.playStartMs
    if s = "playing" then
        showMsg("")
        hideStatic()
        if m.pipActive then m.pipTimer.control = "start"
        if m.mode = "ad" and not m.adStarted then
            m.adStarted = true
            m.adsServed = m.adsServed + 1
            track("impression")
        else if m.mode = "content" and not m.contentStarted then
            m.contentStarted = true
            ' playStart normally opens the stream at the right point already. The position reported with the first
            ' "playing" event is often still 0, so seeking here made the player show a frame, spin and start again.
            ' The first real position report decides instead (see onPosition).
            m.startCheck = (m.seekTarget > 3 and not m.opening)
            if m.opening then m.openTimer.control = "start"
            if not m.opening then
                at = m.video.position
                if m.seekTarget > 3 and at < m.seekTarget - 10 then at = m.seekTarget   ' resume: the first report is often still ~0
                showInfoBar(at, 5.0)                                    ' title start / resume: 5 s
            end if
        else if m.mode = "content" and m.opening = false and m.video.bufferingBar <> invalid and m.video.bufferingBar.visible = false then
            m.video.bufferingBar.visible = true      ' the jump after the opening frame is done: stalls show the spinner again
        end if
    else if s = "finished" then
        if m.mode = "sting" then
            afterSting()
        else if m.mode = "ad" then
            track("complete")
            m.podIndex = m.podIndex + 1
            playCurrentAd()
        else if m.mode = "content" and m.req.mode = "fast" then
            tuneFast(true)                          ' next programme, with an ad break in between
        else if m.mode = "content" then
            stopPip()
            hideScrub()
            reportWatch(m.video.duration, true)
            ProgressRemove(AnyToStr(m.req.id))
            EpProgSet(AnyToStr(m.req.id), AnyToStr(m.req.episodeId), invalid)
            m.mode = "done"
            if m.upNextInfo <> invalid and not m.upNextCancelled then
                if m.upNext.visible then
                    playNext()                     ' the countdown ran with the credits
                else
                    showUpNext(10)                 ' no time was left for it: count down now
                end if
            else
                m.top.closed = true
            end if
        else if m.mode = "live" then
            showMsg("The live stream ended." + Chr(10) + "Press BACK to return.")
        end if
    else if s = "error" then
        if m.mode = "sting" then
            afterSting()                             ' the sting must never block the title
        else if m.mode = "ad" then
            ' a broken ad must never block the title
            m.podIndex = m.podIndex + 1
            playCurrentAd()
        else if m.req.mode = "fast" and m.pb <> invalid and AnyToStr(m.pb.fallback) <> "" then
            ' the CDN's direct Internet Archive link failed: try the archive.org link once
            m.pb.url = m.pb.fallback
            m.pb.fallback = ""
            playContent(fastPosition())
        else if m.req.mode = "fast" then
            hideStatic()
            showMsg("This programme can't be played right now." + Chr(10) + "Press UP / DOWN to change channel, or BACK to return.")
        else
            showMsg("Playback error: " + AnyToStr(m.video.errorMsg) + Chr(10) + "Press BACK to return.")
        end if
    end if
end sub

sub onPosition()
    p = m.video.position
    if m.startCheck = true and m.mode = "content" and m.contentStarted and p > 0 then
        m.startCheck = false
        if p < m.seekTarget - 10 then m.video.seek = m.seekTarget      ' this stream ignored playStart
    end if
    if m.mode = "ad" then
        updateAdLabel(p)
        updateSkip(p)
        if m.adStarted then
            q = nextQuartile(m.adQuart, p, AnyToNum(m.pod[m.podIndex].duration))
            if q <> m.adQuart then
                m.adQuart = q
                track(m.quartEvent)
            end if
        end if
    else if m.mode = "content" and m.contentStarted then
        if m.req.mode = "fast" then trailerWatched(p)
        due = invalid
        for each b in m.midrolls
            if not b.done and p >= b.offset then
                b.done = true          ' if the viewer seeks past several breaks, only the last one plays
                due = b
            end if
        end for
        if due <> invalid and due.ads <> invalid and due.ads.Count() > 0 and due.format = "pip" then
            startPip(due.ads)                     ' title keeps playing full-screen
        else if due <> invalid and due.ads <> invalid and due.ads.Count() > 0 then
            if m.pipActive then stopPip()         ' (format "both") a full-screen break replaces a PIP ad still showing
            m.resumeAt = p
            saveProgress(p)
            startAdPod(due.ads)
            return
        end if
        updateSub(p)
        checkUpNext(p)
        if Abs(p - m.lastSaved) >= 5 then saveProgress(p)
    end if
end sub

sub saveProgress(p as Dynamic)
    m.lastSaved = p
    if m.req = invalid or m.req.mode = "live" or m.req.mode = "fast" or m.req.item = invalid then return
    d = m.video.duration
    if d = invalid or d <= 0 then d = AnyToNum(m.pb.duration)
    if p < 10 then return
    if d > 0 and p > d * 0.95 then
        reportWatch(p, true)
        ProgressRemove(AnyToStr(m.req.id))
        EpProgSet(AnyToStr(m.req.id), AnyToStr(m.req.episodeId), invalid)
        return
    end if
    if Abs(p - m.lastReported) >= 30 then reportWatch(p, false)
    ProgressSet(AnyToStr(m.req.id), {
        item: m.req.item, episodeId: AnyToStr(m.req.episodeId), episodeLabel: AnyToStr(m.req.episodeLabel),
        position: p, duration: d, updated: NowSecs()
    })
    EpProgSet(AnyToStr(m.req.id), AnyToStr(m.req.episodeId), { position: p, duration: d })
end sub

' Watch history for the recommendation agent (CDN /api/watch -> MCP get_viewer_profile)
sub reportWatch(p as Dynamic, finished as Boolean)
    if m.req = invalid or m.req.mode = "live" or m.req.mode = "fast" then return
    if m.reportedDone = true then return
    if finished then m.reportedDone = true
    m.lastReported = AnyToNum(p)
    d = m.video.duration
    if d = invalid or d <= 0 then d = AnyToNum(m.pb.duration)
    m.tasks.Push(ApiPost("/api/watch", { viewer: m.global.viewerId, name: m.global.viewerName, titleId: AnyToStr(m.req.id),
        episodeId: AnyToStr(m.req.episodeId), position: AnyToNum(p), duration: AnyToNum(d), finished: finished }))
    if m.tasks.Count() > 12 then m.tasks.Shift()
end sub

sub track(ev as String, at = -1 as Dynamic)
    if m.pod = invalid or m.podIndex >= m.pod.Count() then return
    trackAd(m.pod[m.podIndex], ev, at)
end sub

' ad events -> CDN /api/track (impressions, quartiles, completes, skips; viewer for frequency caps)
sub trackAd(ad as Object, ev as String, at = -1 as Dynamic)
    if ad = invalid then return
    body = { event: ev, adId: ad.id, titleId: AnyToStr(m.req.id), viewer: AnyToStr(m.global.viewerId) }
    if at >= 0 then body["at"] = at
    m.tasks.Push(ApiPost("/api/track", body))
    if m.tasks.Count() > 12 then m.tasks.Shift()
end sub

sub showMsg(text as String)
    m.msg.text = text
    m.msg.visible = (text <> "")
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    KeyPing()
    if not press then
        if key = m.holdKey then stopScrubHold()     ' released a held seek key
        return false
    end if
    if m.upNext.visible then
        if key = "OK" or key = "play" then
            playNext()
            return true
        else if key = "back" then
            cancelUpNext()
            if m.mode = "done" then m.top.closed = true
            return true
        end if
    end if
    if m.scrubbing and key = "back" then
        hideScrub()
        m.video.control = "resume"
        return true
    end if
    if key = "OK" and m.pipActive and not m.scrubbing and m.pipSkipAfter > 0 and pipElapsed() >= m.pipSkipAfter then
        skipPip()
        return true
    end if
    if m.mode = "sting" and (key = "OK" or key = "play") then
        afterSting()                                 ' OK / PLAY skip the sting
        return true
    end if
    if handleScrubKey(key) then return true
    if key = "back" then
        resetChat()
        m.statsTimer.control = "stop"
        sendTelemetry("closed")
        m.netTimer.control = "stop"
        stopPip()
        if m.mode = "content" and m.contentStarted then
            saveProgress(m.video.position)
            if m.video.position >= 10 then reportWatch(m.video.position, false)
        end if
        m.mode = "closing"
        m.video.control = "stop"
        m.top.closed = true
        return true
    end if
    if m.req <> invalid and m.req.mode = "fast" and key = "options" then
        toggleStats()
        return true
    end if
    if m.req <> invalid and m.req.mode <> "fast" and key = "up" then
        toggleStats()
        return true
    end if
    if m.req <> invalid and m.req.mode = "fast" then
        if key = "up" or key = "down" or key = "channelup" or key = "channeldown" then
            n = m.fastChannels.Count()
            if key = "up" or key = "channelup" then
                m.fastIndex = (m.fastIndex + 1) MOD n
            else
                m.fastIndex = (m.fastIndex - 1 + n) MOD n
            end if
            m.video.control = "stop"
            m.adBox.visible = false
            m.adName.visible = false
            m.skipBox.visible = false
            tuneFast(false)
            return true
        else if key = "OK" and m.mode = "content" then
            showBanner()
            return true
        end if
    end if
    if key = "options" and m.mode = "live" then
        toggleChat()
        return true
    end if
    if key = "options" and m.mode <> "live" then
        cycleSubtitles()
        return true
    end if
    if m.mode = "ad" and key = "OK" and m.adStarted and m.adSkipAfter > 0 and m.video.position >= m.adSkipAfter then
        skipAd()
        return true
    end if
    if m.mode = "sting" then return true
    if m.mode = "ad" then return true          ' no seeking during ads (skippable ads: OK after the countdown)
    return false
end function

' ---------------------------------------------------------------- subtitles
function preferredTrack() as Integer
    want = SubsLanguage()
    for i = 0 to m.subTracks.Count() - 1
        if AnyToStr(m.subTracks[i].label) = want then return i
    end for
    ' episodes label the same language differently ("English" vs "English (Full English)"): match the first word
    first = LCase(want.Split(" (")[0].Trim())
    if first <> "" then
        for i = 0 to m.subTracks.Count() - 1
            if Left(LCase(AnyToStr(m.subTracks[i].label)), Len(first)) = first then return i
        end for
    end if
    return 0
end function

sub selectSubtitle(idx as Integer)
    m.subIndex = idx
    m.cues = []
    m.cueShown = -1
    hideSub()
    if idx < 0 or idx >= m.subTracks.Count() then return
    m.tasks.Push(ApiGetUrl(m.subTracks[idx].cuesUrl, "onCues"))
end sub

sub onCues(ev as Object)
    r = ev.getData()
    if r = invalid or r.cues = invalid then
        showToast("CC unavailable")
        return
    end if
    m.cues = r.cues
    m.cueShown = -1
end sub

' Off -> track 1 -> track 2 ... -> Off   (Roku remote: the * options key)
sub cycleSubtitles()
    if m.subTracks.Count() = 0 then
        showToast("No CC")
        return
    end if
    nxt = m.subIndex + 1
    if nxt >= m.subTracks.Count() then nxt = -1
    if nxt < 0 then
        SetSubsEnabled(false)
        selectSubtitle(-1)
        showToast("CC: Off")
    else
        SetSubsEnabled(true)
        SetSubsLanguage(AnyToStr(m.subTracks[nxt].label))
        selectSubtitle(nxt)
        showToast("CC: " + AnyToStr(m.subTracks[nxt].label))
    end if
end sub

' binary search for the cue covering position p
sub updateSub(p as Dynamic)
    if m.subIndex < 0 or m.cues.Count() = 0 then return
    lo = 0
    hi = m.cues.Count() - 1
    found = -1
    while lo <= hi
        mid = Int((lo + hi) / 2)
        if m.cues[mid].s <= p then
            found = mid
            lo = mid + 1
        else
            hi = mid - 1
        end if
    end while
    if found >= 0 and p > m.cues[found].e then found = -1
    if found = m.cueShown then return
    m.cueShown = found
    if found < 0 then
        hideSub()
        return
    end if
    m.subText.text = m.cues[found].t
    m.subShadow.text = m.cues[found].t
    r = m.subText.boundingRect()
    w = 0
    h = 0
    if r <> invalid then
        w = r.width
        h = r.height
    end if
    if w <= 0 then w = 1040
    if h <= 0 then h = 34
    if w > 1040 then w = 1040
    m.subText.translation = [120, 0]
    m.subShadow.translation = [122, 2]
    m.subBg.width = w + 32
    m.subBg.height = h + 14
    m.subBg.translation = [120 + (1040 - w) / 2 - 16, -7]
    m.subBox.translation = [0, m.subBottom - h]
    m.subBox.visible = true
end sub

sub hideSub()
    m.subBox.visible = false
    m.cueShown = -1
end sub

sub showToast(text as String)
    m.toastText.text = text
    m.toast.visible = true
    m.toastTimer.control = "stop"
    m.toastTimer.control = "start"
end sub

sub hideToast()
    m.toast.visible = false
end sub

' ---------------------------------------------------------------- Retro TV (FAST)
sub tuneFast(isBreak as Boolean)
    m.mode = "tuning"
    hideSub()
    showMsg("")
    id = m.fastChannels[m.fastIndex]
    m.req.channelId = id
    hideBanner()
    showStatic()
    brk = "0"
    if isBreak then brk = "1"
    api = AnyToStr(m.req.api)
    if api = "" then api = "/api/fast"
    q = { break: brk }
    if m.global.profilesOn = true then q.viewer = AnyToStr(m.global.viewerId)     ' Kids profiles: CDN checks the channel
    ' Trailer+ rows: the chosen classic plays first (from the start), then the channel carries on live
    if AnyToStr(m.req.startItem) <> "" then
        q.item = AnyToStr(m.req.startItem)
        m.req.startItem = ""
    end if
    m.tasks.Push(ApiGet(api + "/tune/" + id, "onFastTune", q))
    if m.tasks.Count() > 12 then m.tasks.Shift()
end sub

sub onFastTune(ev as Object)
    r = ev.getData()
    if r = invalid or r.error <> invalid or r.program = invalid then
        hideStatic()
        why = "channel unavailable"
        if r <> invalid and r.error <> invalid then why = r.error
        showMsg(why + Chr(10) + "Press UP / DOWN to change channel, or BACK to return.")
        return
    end if
    if r.channel.id <> m.fastChannels[m.fastIndex] then return     ' viewer already flipped again
    m.fast = r
    m.fastClock = CreateObject("roTimespan")
    if r.fromStart = true then m.fastClock = invalid     ' a trailer picked on Trailer+: from 0:00, after its ad
    m.fastOffset = AnyToNum(r.offset)
    ' Nexus TV > ARD Live: the broadcaster's own live HLS stream, joined at the live edge
    fmt = AnyToStr(r.program.streamFormat)
    if fmt = "" then fmt = "mp4"
    isLive = (r.live = true)
    if isLive then m.fastClock = invalid
    m.pb = { url: r.program.url, fallback: AnyToStr(r.program.fallbackUrl), streamFormat: fmt, duration: r.program.duration, live: isLive,
             title: Pad2(Int(AnyToNum(r.channel.number))) + "  " + AnyToStr(r.channel.name) + "  ·  " + AnyToStr(r.program.title) }
    m.midrolls = []
    m.subTracks = []
    showBanner()
    if r.ads <> invalid and r.ads.Count() > 0 then
        startAdPod(r.ads)
    else
        playContent(fastPosition())
    end if
end sub

' Trailer+ classic channels: once half of a trailer has been watched, its genres count towards the
' viewer's For You channel (once per trailer)
sub trailerWatched(p as Float)
    if AnyToStr(m.req.api) <> "/api/trailers" or m.fast = invalid or m.fast.program = invalid then return
    start = EpochOf(m.fast.program.start)
    if m.trailerCounted = start then return
    dur = AnyToNum(m.fast.program.duration)
    if dur <= 0 or p - m.seekTarget < dur * 0.5 then return
    m.trailerCounted = start
    id = AnyToStr(m.fast.channel.id)
    m.tasks.Push(ApiPost("/api/trailers/watched", { viewer: AnyToStr(m.global.viewerId), channel: id, schedId: id, start: start,
                                                                      item: AnyToStr(m.fast.program.item) }))
end sub

' where the programme is "now" (broadcast time), counting time spent on ads/tuning
function fastPosition() as Float
    if m.fastClock = invalid then return 0
    return m.fastOffset + m.fastClock.TotalMilliseconds() / 1000.0
end function

sub showBanner()
    if m.fast = invalid then return
    r = m.fast
    m.top.findNode("bannerAccent").color = AnyToStr(r.channel.color)
    m.top.findNode("bnNum").text = Pad2(Int(AnyToNum(r.channel.number)))
    section = AnyToStr(m.req.section)
    if section = "" then section = "Retro TV"
    bn = UCase(AnyToStr(r.channel.name))
    if AnyToStr(r.channel.region) <> "" then bn = bn + "   ·   " + UCase(AnyToStr(r.channel.region))
    m.top.findNode("bnName").text = bn + "   ·   " + UCase(section)
    m.top.findNode("bnNow").text = AnyToStr(r.program.title)
    timeLine = clockText(r.program.start) + " – " + clockText(r.program.end)
    if AnyToStr(r.program.show) <> "" and LCase(AnyToStr(r.program.show)) <> LCase(AnyToStr(r.program.title)) then timeLine = timeLine + "   ·   " + AnyToStr(r.program.show)
    m.top.findNode("bnTime").text = timeLine
    nx = ""
    if r.next <> invalid then nx = "NEXT  " + clockText(r.next.start) + "   " + AnyToStr(r.next.title)
    m.top.findNode("bnNext").text = nx
    m.banner.visible = true
    m.bannerTimer.control = "stop"
    m.bannerTimer.control = "start"
end sub

sub hideBanner()
    m.banner.visible = false
end sub

function clockText(epoch as Dynamic) as String
    d = CreateObject("roDateTime")
    d.FromSeconds(EpochOf(epoch))
    d.ToLocalTime()
    return Pad2(d.GetHours()) + ":" + Pad2(d.GetMinutes())
end function

sub showStatic()
    onStaticTick()
    m.static.visible = true
    m.staticTimer.control = "start"
    if m.fastChannels <> invalid then
        m.staticCh.text = "CH " + Pad2(m.fastIndex + 1)
        m.staticCh.visible = true
    end if
end sub

sub hideStatic()
    m.staticTimer.control = "stop"
    m.static.visible = false
    m.staticCh.visible = false
end sub

' Tuning noise: one small snow texture (tools/tv_noise.swift) shown twice at 4x / 2x and jumped to random
' offsets every tick, so it reads as live snow; a bright band rolls down the picture like a tuner losing
' vertical hold, with the odd tear line and a slight brightness flicker.
sub onStaticTick()
    m.noiseA.translation = [-Rnd(640), -Rnd(360)]
    m.noiseB.translation = [-Rnd(640), -Rnd(360)]
    m.rollY = m.rollY + 17 + Rnd(10)
    if m.rollY > 760 then m.rollY = -120
    m.rollBand.translation = [0, m.rollY]
    m.rollDark.translation = [0, m.rollY + 120]
    m.tearLine.visible = (Rnd(5) = 1)
    if m.tearLine.visible then m.tearLine.translation = [0, Rnd(720)]
    m.static.opacity = 0.82 + Rnd(18) / 100.0
end sub

' ---------------------------------------------------------------- picture-in-picture ads
' Roku has one video decoder, so the ad is a silent 10 fps flip-book of sprite sheets made by the CDN.
sub startPip(pod as Object)
    ' Each PIP ad must play to its end: never one longer than what is left of the title, and a new
    ' break while one is still showing is queued behind it instead of replacing it.
    left = AnyToNum(m.video.duration) - m.video.position - 2
    queued = 0
    if m.pipActive then
        for i = m.pipIndex to m.pipPod.Count() - 1
            queued = queued + pipLen(m.pipPod[i])
        end for
        queued = queued - pipElapsed()
    else
        m.pipPod = []
        m.pipIndex = 0
    end if
    added = 0
    for each ad in pod
        if ad.pip <> invalid and ad.pip.sheets <> invalid and ad.pip.sheets.Count() > 0 then
            if AnyToNum(m.video.duration) <= 0 or queued + pipLen(ad) <= left then
                m.pipPod.Push(ad)
                queued = queued + pipLen(ad)
                added = added + 1
            end if
        end if
    end for
    if added = 0 or m.pipActive then return
    showPipAd()
end sub

function pipLen(ad as Object) as Float
    return AnyToNum(ad.pip.frames) / AnyToNum(ad.pip.fps)
end function

sub showPipAd()
    ad = m.pipPod[m.pipIndex]
    m.pipSkipAfter = AnyToNum(ad.skipAfter)
    meta = ad.pip
    scale = Sqr(m.pipSize / 100.0)                 ' % of screen AREA -> edge scale
    w = Int(1280 * scale)
    h = Int(720 * scale)
    m.pipW = w
    m.pipH = h
    m.pipMeta = meta
    m.pip.translation = [1280 - w - 40, 720 - h - 40]
    m.top.findNode("pipShadow").width = w
    m.top.findNode("pipShadow").height = h
    m.top.findNode("pipFrame").width = w + 6
    m.top.findNode("pipFrame").height = h + 6
    m.top.findNode("pipBg").width = w
    m.top.findNode("pipBg").height = h
    m.pipClip.clippingRect = [0, 0, w, h]
    m.pipName.text = "Advertisement  ·  " + AnyToStr(ad.name)
    m.pipName.translation = [w - 400, -24]
    ' Only a few sheets are loaded at a time (each is a 1920x1080 texture, about 8 MB; a 60 s ad has 67).
    ' Loading them all at once overflowed the Roku's graphics memory, which then dropped and reloaded
    ' sheets mid-ad: black and skipped frames. The previous ad's sheets stay on screen until this one's
    ' first sheet has loaded, so a pod never flashes black between ads.
    for each k in m.pipSlots
        m.pipOld.Push(m.pipSlots[k])
    end for
    m.pipSlots = {}
    m.pipHoldStart = -1
    m.pipFrameNo = 0
    m.pipStarted = false
    m.pipWait = 0
    m.pipTimer.duration = 0.05                     ' ticks only sample the clock; frames follow real time
    m.subBottom = 720 - h - 70                     ' keep subtitles clear of the PIP window
    m.cueShown = -1
    pipLoadSheets(0)
    m.pip.visible = (m.pipOld.Count() > 0)          ' a first ad appears once its first sheet is ready
    m.pipActive = true
    m.pipTimer.control = "start"
    m.pipSkipAfter = AnyToNum(ad.skipAfter)
    m.pipQuart = 0
    m.pipCount.text = "AD"
    m.skipBox.visible = false
end sub

' Keep sheets first to first + 2 loaded (6 s ahead), plus first - 1 until the new one shows and drop the ones before them.
sub pipLoadSheets(first as Integer)
    meta = m.pipMeta
    n = meta.sheets.Count()
    old = []
    for each k in m.pipSlots
        if Val(k) < first - 1 then old.Push(k)          ' keep the one before: it shows while the next loads
    end for
    for each k in old
        m.pipSheets.removeChild(m.pipSlots[k])
        m.pipSlots.Delete(k)
    end for
    for i = first to first + 2
        if i < n and m.pipSlots[i.ToStr()] = invalid then
            p = m.pipSheets.createChild("Poster")
            p.width = Int(AnyToNum(meta.cols)) * m.pipW
            p.height = Int(AnyToNum(meta.rows)) * m.pipH
            p.loadWidth = Int(AnyToNum(meta.cols)) * Int(AnyToNum(meta.frameWidth))     ' decode at file size, once
            p.loadHeight = Int(AnyToNum(meta.rows)) * Int(AnyToNum(meta.frameHeight))
            p.loadDisplayMode = "scaleToFill"
            p.visible = false
            p.uri = meta.sheets[i]
            m.pipSlots[i.ToStr()] = p
        end if
    end for
end sub

function pipSheetReady(sheet as Integer) as Boolean
    p = m.pipSlots[sheet.ToStr()]
    if p = invalid then return false
    return p.loadStatus = "ready" or p.loadStatus = "failed"
end function

sub drawPipFrame()
    meta = m.pipMeta
    per = Int(AnyToNum(meta.perSheet))
    cols = Int(AnyToNum(meta.cols))
    sheet = Int(m.pipFrameNo / per)
    idx = m.pipFrameNo MOD per
    cur = m.pipSlots[sheet.ToStr()]
    if cur <> invalid then
        cur.translation = [-(idx MOD cols) * m.pipW, -Int(idx / cols) * m.pipH]
        cur.visible = true
        for each k in m.pipSlots                    ' hide the others only once this one is showing
            if m.pipSlots[k] <> invalid and Val(k) <> sheet then m.pipSlots[k].visible = false
        end for
    end if
    remain = (AnyToNum(meta.frames) - m.pipFrameNo) / AnyToNum(meta.fps)
    if remain < 0 then remain = 0
    label = "AD  " + FmtTime(remain + 0.99)
    if m.pipPod.Count() > 1 then label = "AD " + AnyToStr(m.pipIndex + 1) + "/" + AnyToStr(m.pipPod.Count()) + "  " + FmtTime(remain + 0.99)
    m.pipCount.text = label
    if m.pipSkipAfter > 0 then
        ' skip chip just left of the PIP window, aligned with its bottom edge
        m.skipBox.translation = [m.pip.translation[0] - 262, m.pip.translation[1] + m.pipH - 46]
        m.skipBox.visible = true
        showSkipState(m.pipSkipAfter - pipElapsed())
    else
        m.skipBox.visible = false
    end if
end sub

sub onPipTick()
    if not m.pipActive then return
    if not m.pipStarted then
        ' wait for the first sheet (up to 5 s) before the ad counts as shown
        m.pipWait = m.pipWait + 1
        if not pipSheetReady(0) and m.pipWait * m.pipTimer.duration < 5 then return
        for each p in m.pipOld
            m.pipSheets.removeChild(p)
        end for
        m.pipOld = []
        m.pipStarted = true
        m.pip.visible = true
        m.pipWait = 0
        m.pipClock = CreateObject("roTimespan")
        m.pipClock.Mark()
        m.pipPausedMs = 0
        m.pipHoldStart = -1
        drawPipFrame()
        trackAd(m.pipPod[m.pipIndex], "impression")
        m.adsServed = m.adsServed + 1
        return
    end if
    ' The frame comes from the clock, not from counting ticks: the Roku fires timers late while video
    ' plays, and counting ticks made ads run at about half speed. A late tick skips frames instead.
    now = m.pipClock.TotalMilliseconds()
    per = Int(AnyToNum(m.pipMeta.perSheet))
    fps = AnyToNum(m.pipMeta.fps)
    if m.pipHoldStart >= 0 then
        ' waiting for a sheet: the last frame stays up and the ad clock stops (2 s at most), never black
        if not pipSheetReady(m.pipHoldSheet) and now - m.pipHoldStart < 2000 then return
        m.pipPausedMs = m.pipPausedMs + (now - m.pipHoldStart)
        m.pipHoldStart = -1
    end if
    nxt = Int((now - m.pipPausedMs) * fps / 1000)
    if nxt <= m.pipFrameNo then return
    if nxt > Int(AnyToNum(m.pipMeta.frames)) then nxt = Int(AnyToNum(m.pipMeta.frames))
    sheet = Int(nxt / per)
    if sheet <> Int(m.pipFrameNo / per) and nxt < Int(AnyToNum(m.pipMeta.frames)) then
        pipLoadSheets(sheet)
        if not pipSheetReady(sheet) then
            m.pipHoldStart = now
            m.pipHoldSheet = sheet
            return
        end if
    end if
    m.pipFrameNo = nxt
    if m.pipFrameNo >= Int(AnyToNum(m.pipMeta.frames)) then
        trackAd(m.pipPod[m.pipIndex], "complete")
        nextPip()
        return
    end if
    q = nextQuartile(m.pipQuart, pipElapsed(), AnyToNum(m.pipMeta.frames) / AnyToNum(m.pipMeta.fps))
    if q <> m.pipQuart then
        m.pipQuart = q
        trackAd(m.pipPod[m.pipIndex], m.quartEvent)
    end if
    drawPipFrame()
end sub

sub nextPip()
    m.pipIndex = m.pipIndex + 1
    if m.pipIndex < m.pipPod.Count() then
        showPipAd()
    else
        stopPip()
    end if
end sub

function pipElapsed() as Float
    if m.pipMeta = invalid then return 0
    return m.pipFrameNo / AnyToNum(m.pipMeta.fps)
end function

sub skipPip()
    trackAd(m.pipPod[m.pipIndex], "skip", pipElapsed())
    nextPip()
end sub

sub stopPip()
    m.pipTimer.control = "stop"
    m.pipActive = false
    m.pip.visible = false
    m.skipBox.visible = false
    m.skipBox.translation = [1004, 608]
    m.subBottom = 650
    m.cueShown = -1
    if m.pipSheets <> invalid then m.pipSheets.removeChildrenIndex(m.pipSheets.getChildCount(), 0)
    m.pipSlots = {}
    m.pipOld = []
end sub

' ---------------------------------------------------------------- stats for nerds
sub toggleStats()
    m.statsOn = not m.statsOn
    m.statsPanel.visible = m.statsOn
    if m.statsOn then
        m.statsTick = 0
        onStatsTick()
        m.statsTimer.control = "start"
    else
        m.statsTimer.control = "stop"
    end if
end sub

function fmtMB(bytes as Dynamic) as String
    return AnyToStr(Int(AnyToNum(bytes) / 1048576 + 0.5)) + " MB"
end function

' CPU and memory of this app: from the Roku's developer ECP, read by the CDN (cdn/devperf.py) and returned
' with /api/stats/client. Without it (simulator, dev mode off) memory falls back to roAppMemoryMonitor.
function PerfRows() as Object
    out = { cpu: "n/a", mem: "n/a", tex: "n/a" }
    p = m.perf
    s = invalid
    if p <> invalid then s = p.sample
    if s <> invalid then
        out.cpu = AnyToStr(s.cpu) + " %   (user " + AnyToStr(s.user) + "  ·  sys " + AnyToStr(s.sys) + ")"
        if p.peak <> invalid and p.peak.cpu <> invalid then out.cpu = out.cpu + "   ·   peak " + AnyToStr(p.peak.cpu) + " %"
        out.mem = fmtMB(s.used) + " / " + fmtMB(s.limit)
        if AnyToNum(s.limit) > 0 then out.mem = out.mem + "  (" + AnyToStr(Int(AnyToNum(s.used) * 100 / AnyToNum(s.limit))) + " %)"
        out.mem = out.mem + "   ·   anon " + fmtMB(s.anon) + "  ·  file " + fmtMB(s.file)
        if AnyToNum(s.texMax) > 0 then
            out.tex = fmtMB(s.tex) + " / " + fmtMB(s.texMax) + "  (" + AnyToStr(Int(AnyToNum(s.tex) * 100 / AnyToNum(s.texMax))) + " %)   textures"
        end if
    else
        if p <> invalid and AnyToStr(p.state) = "unavailable" then out.cpu = "n/a   (no developer ECP on this device)"
        if p <> invalid and AnyToStr(p.state) = "inactive" then out.cpu = "n/a   (" + AnyToStr(p.note) + ")"
        am = m.global.appMem
        if am <> invalid and am.limitPercent <> invalid then
            out.mem = AnyToStr(am.limitPercent) + " % of limit"
            if am.availableKB <> invalid then out.mem = out.mem + "   ·   " + AnyToStr(Int(AnyToNum(am.availableKB) / 1024)) + " MB free"
            out.mem = out.mem + "  (app)"
        end if
    end if
    am = m.global.appMem
    if am <> invalid and am.warning <> invalid then out.mem = out.mem + "   ·   LOW MEMORY: " + AnyToStr(am.warning)
    return out
end function

function fmtRate(bps as Dynamic) as String
    b = AnyToNum(bps)
    if b <= 0 then return "n/a"
    if b >= 1000000 then return Str(Int(b / 100000) / 10.0).Trim() + " Mb/s"
    return AnyToStr(Int(b / 1000)) + " kb/s"
end function

function sourceLabel(url as String) as String
    if Instr(1, url, "/hlsproxy") > 0 or Instr(1, url, "/live/") > 0 then return "Live relay via NEXUS CDN"
    if Instr(1, url, ".sim.mkv") > 0 then return "Local CDN  ·  simulator AAC copy"
    if Left(url, Len(m.global.cdn)) = m.global.cdn then return "Local CDN"
    if Instr(1, url, "archive.org") > 0 then return "Internet Archive (direct)"
    if Instr(1, url, "live-video.net") > 0 or Instr(1, url, "kick") > 0 then return "Kick (direct)"
    return "Remote"
end function

sub onStatsTick()
    m.statsTick = m.statsTick + 1
    if m.statsTick MOD 2 = 1 then
        m.pingStart = m.statsClock.TotalMilliseconds()
        m.tasks.Push(ApiGet("/api/stats/client", "onClientStats"))
        if m.tasks.Count() > 12 then m.tasks.Shift()
    end if
    v = m.video
    url = ""
    if v.content <> invalid then url = AnyToStr(v.content.url)
    media = invalid
    if m.pb <> invalid and m.mode <> "ad" and m.mode <> "live" then media = m.pb.media

    ' --- resolution / codecs (device first, CDN file info as fallback)
    res = "n/a"
    seg = v.streamingSegment
    vl = VideoLevel()
    if vl.height > 0 and vl.width > 0 then res = AnyToStr(vl.width) + "×" + AnyToStr(vl.height) + "  (" + vl.src + ")"
    if res = "n/a" and media <> invalid and media.width <> invalid then
        res = AnyToStr(media.width) + "×" + AnyToStr(media.height)
        if media.fps <> invalid then res = res + "  ·  " + AnyToStr(media.fps) + " fps"
        res = res + "  (CDN)"
    end if
    codecs = "n/a"
    if AnyToStr(v.videoFormat) <> "" then codecs = AnyToStr(v.videoFormat) + " · " + AnyToStr(v.audioFormat) + "  (device)"
    if codecs = "n/a" and media <> invalid and media.video <> invalid then
        codecs = AnyToStr(media.video) + "  ·  " + AnyToStr(media.audio)
        if media.channels <> invalid then codecs = codecs + " " + AnyToStr(media.channels) + "ch"
        codecs = codecs + "  (CDN)"
    end if
    fmt = "n/a"
    if v.content <> invalid then fmt = UCase(AnyToStr(v.content.streamFormat))
    if media <> invalid and media.container <> invalid and UCase(AnyToStr(media.container)) <> fmt then fmt = fmt + "  ·  " + AnyToStr(media.container)
    if fmt = "MP4" or fmt = "MKV  ·  Matroska" then fmt = fmt + "  (progressive)"
    if fmt = "HLS" then fmt = "HLS  (adaptive segments)"
    if Left(fmt, 3) = "HLS" and m.mode = "content" then fmt = "HLS  ·  fMP4 segments"
    ' --- adaptive ladder: levels on the CDN and the one playing now
    ladder = "n/a"
    ad = invalid
    if m.pb <> invalid and m.mode = "content" then ad = m.pb.adaptive
    if ad <> invalid and ad.levels <> invalid and ad.levels.Count() > 0 then
        ladder = ""
        nowH = vl.height
        for each lv in ad.levels
            if ladder <> "" then ladder = ladder + " "
            if nowH > 0 and AnyToNum(lv.height) = nowH then
                ladder = ladder + "[" + AnyToStr(lv.height) + "p]"
            else
                ladder = ladder + AnyToStr(lv.height) + "p"
            end if
        end for
        if nowH = 0 then
            ladder = ladder + "   ·   player picks by throughput"
        else if vl.src = "CDN" then
            ladder = ladder + "  (CDN)"
        end if
    else if ad <> invalid and ad.preparing <> invalid then
        ladder = "single file now  ·  ladder " + AnyToStr(ad.preparing.state)
        if AnyToNum(ad.preparing.progress) > 0 then ladder = ladder + " " + AnyToStr(Int(AnyToNum(ad.preparing.progress) * 100)) + "%"
    end if

    ' --- bitrates
    rendition = "n/a"
    if vl.bps > 0 then rendition = fmtRate(vl.bps) + "  (" + vl.src + ")"
    if rendition = "n/a" and media <> invalid and media.avgBitrate <> invalid then rendition = fmtRate(media.avgBitrate) + " avg  (CDN)"
    thr = "n/a"
    si = v.streamInfo
    if si <> invalid and si.measuredBitrate <> invalid and AnyToNum(si.measuredBitrate) > 0 then thr = fmtRate(si.measuredBitrate) + "  (device)"
    cdnBps = 0
    if m.cdnStream <> invalid then cdnBps = AnyToNum(m.cdnStream.bps)
    if thr = "n/a" and m.cdnStream <> invalid then
        delivered = AnyToNum(m.cdnStream.bytes)
        mb = Str(Int(delivered / 100000) / 10.0).Trim() + " MB delivered"
        if cdnBps > 0 then
            thr = fmtRate(cdnBps) + "  ·  " + mb + "  (CDN)"
        else
            thr = "idle  ·  " + mb + "  (CDN, buffered ahead)"
        end if
    end if

    ' --- buffer & stalls
    buf = BufferText()
    stall = m.stallMs
    if m.stallStart >= 0 then stall = stall + (m.statsClock.TotalMilliseconds() - m.stallStart)
    buf = buf + "   ·   rebuffers " + AnyToStr(m.rebuffers) + " (" + Str(Int(stall / 100) / 10.0).Trim() + " s)"
    startup = "n/a"
    if m.ttff >= 0 then startup = Str(Int(m.ttff / 100) / 10.0).Trim() + " s to first frame"

    ' --- source
    src = sourceLabel(url)
    if m.pingMs >= 0 then src = src + "   ·   API round trip " + AnyToStr(m.pingMs) + " ms"

    ' --- playback, ads, subtitles
    posTxt = FmtTime(v.position)
    if AnyToNum(v.duration) > 0 then posTxt = posTxt + " / " + FmtTime(v.duration)
    posTxt = posTxt + "   ·   " + AnyToStr(v.state) + "   ·   " + m.mode
    ads = "n/a"
    if m.req.mode = "fast" then
        ads = "break between programmes   ·   served " + AnyToStr(m.adsServed)
    else if m.req.mode <> "live" then
        nxt = invalid
        nxtFmt = ""
        for each b in m.midrolls
            if not b.done and (nxt = invalid or b.offset < nxt) then
                nxt = b.offset
                nxtFmt = UCase(AnyToStr(b.format))
            end if
        end for
        ads = UCase(m.adFormat)
        if nxt <> invalid then ads = ads + "   ·   next " + FmtTime(nxt) + " " + nxtFmt else ads = ads + "   ·   no more breaks"
        ads = ads + "   ·   served " + AnyToStr(m.adsServed)
    end if
    subs = "off"
    if m.subIndex >= 0 and m.subIndex < m.subTracks.Count() then subs = AnyToStr(m.subTracks[m.subIndex].label) + "  (" + AnyToStr(m.cues.Count()) + " cues)"
    if m.subTracks.Count() = 0 then subs = "none"

    pf = PerfRows()
    keys = ["RESOLUTION", "CODECS", "FORMAT", "ADAPTIVE", "BITRATE", "THROUGHPUT", "BUFFER", "STARTUP", "SOURCE", "PLAYBACK", "ADS", "SUBTITLES", "CPU", "MEMORY", "GRAPHICS"]
    vals = [res, codecs, fmt, ladder, rendition, thr, buf, startup, src, posTxt, ads, subs, pf.cpu, pf.mem, pf.tex]
    m.statsKeys.text = JoinArr(keys, Chr(10))
    m.statsVals.text = JoinArr(vals, Chr(10))

    ' --- sparkline: throughput over the last 60 s
    sample = cdnBps
    if si <> invalid and si.measuredBitrate <> invalid and AnyToNum(si.measuredBitrate) > 0 then sample = AnyToNum(si.measuredBitrate)
    m.sparkVals.Push(sample)
    if m.sparkVals.Count() > 60 then m.sparkVals.Shift()
    mx = 1000000
    for each x in m.sparkVals
        if x > mx then mx = x
    end for
    off = 60 - m.sparkVals.Count()
    for i = 0 to 59
        h = 1
        if i >= off then h = Int(AnyToNum(m.sparkVals[i - off]) / mx * 52) + 1
        m.sparkBars[i].height = h
        m.sparkBars[i].translation = [i * 9, -h]
    end for
    m.top.findNode("sparkHead").text = "THROUGHPUT · LAST 60 S   (PEAK " + fmtRate(mx) + ")"
end sub

sub onClientStats(ev as Object)
    r = ev.getData()
    m.pingMs = Int(m.statsClock.TotalMilliseconds() - m.pingStart)
    m.cdnStream = invalid
    if r <> invalid then m.perf = r.perf
    if r = invalid or r.streams = invalid then return
    url = ""
    if m.video.content <> invalid then url = AnyToStr(m.video.content.url)
    for each st in r.streams
        if Instr(1, url, AnyToStr(st.resource)) > 0 then
            m.cdnStream = st
            exit for
        end if
    end for
    ' HLS: the furthest NEXUS segment the CDN has sent this TV (buffer fallback for players that don't report)
    m.cdnHlsEnd = -1
    lvlH = 0
    newest = 1000000.0
    rx = CreateObject("roRegex", "/hls/.*seg(\d+)\.m4s", "")
    rxl = CreateObject("roRegex", "/hls/[^/]+/(\d+)p/seg", "")
    ' the most recently sent video segment: its level, and where the download has got to
    ' (newest, not furthest: a seek or resume can leave segments far ahead from a minute ago)
    for each st in r.streams
        res = AnyToStr(st.resource)
        ml = rxl.Match(res)
        mt = rx.Match(res)
        if ml.Count() > 1 and mt.Count() > 1 and AnyToNum(st.last) < newest then
            newest = AnyToNum(st.last)
            lvlH = Int(Val(ml[1]))
            m.cdnHlsEnd = Val(mt[1]) * 6.0
        end if
    end for
    if lvlH > 0 then m.cdnLevelH = lvlH              ' keep the last level seen once the player stops fetching
    if m.cdnStream = invalid and r.streams.Count() > 0 then
        for each st in r.streams
            if st.kind = "video" or st.kind = "live" or st.kind = "ad" then
                m.cdnStream = st
                exit for
            end if
        end for
    end if
end sub

' ================================================================ scrubbing with thumbnail previews
' The CDN makes one thumbnail every `trick.interval` seconds (data/trick/<key>/NNNNN.jpg).
function canScrub() as Boolean
    if m.req = invalid or m.req.mode = "fast" or m.req.mode = "live" then return false
    return m.mode = "content" and m.contentStarted
end function

function handleScrubKey(key as String) as Boolean
    if not canScrub() then return false
    dirn = 0
    big = false
    if key = "left" then dirn = -1
    if key = "right" then dirn = 1
    if key = "rewind" or key = "replay" then
        dirn = -1
        big = true
    end if
    if key = "fastforward" then
        dirn = 1
        big = true
    end if
    if dirn <> 0 then
        if not m.scrubbing then
            m.scrubbing = true
            m.scrubPos = m.video.position
            m.scrubRun = 0
            m.video.control = "pause"
        end if
        ' quick repeated presses (or holding the key) speed up: 10s, 30s, 60s, 120s steps
        if m.scrubClock.TotalMilliseconds() < 450 then m.scrubRun = m.scrubRun + 1 else m.scrubRun = 0
        m.scrubClock.Mark()
        steps = [10, 10, 10, 30, 30, 60, 60, 120]
        st = 120
        if m.scrubRun < steps.Count() then st = steps[m.scrubRun]
        if big then st = st * 3
        m.scrubPos = m.scrubPos + dirn * st
        drawScrub()
        ' holding the key keeps seeking until it is released (Roku sends one press and one release, no repeats)
        m.holdKey = key
        m.holdDir = dirn
        m.holdBig = big
        m.holdTicks = 0
        m.scrubHoldTimer.control = "start"
        return true
    end if
    if m.scrubbing and (key = "OK" or key = "play") then
        target = m.scrubPos
        hideScrub()
        m.video.seek = target
        m.video.control = "resume"
        showInfoBar(target)
        return true
    end if
    ' m.barHold = paused by the viewer (PLAY/PAUSE). Our own flag: the player's "state" can lag behind after
    ' pause -> seek -> resume, which made PLAY/PAUSE resume a video that was already playing.
    if key = "OK" and m.barHold <> true then
        showInfoBar(m.video.position)          ' OK while playing: the bar for 3 s
        return true
    end if
    if key = "play" or key = "OK" then
        if m.barHold = true then
            m.video.control = "resume"
            showInfoBar(m.video.position)
        else
            m.video.control = "pause"
            m.scrubPos = m.video.position
            drawScrub()                 ' paused: show where we are (no auto-hide)
            m.barHold = true
            m.top.findNode("scrubHint").text = "PAUSED   ·   OK  PLAY   ·   LEFT / RIGHT  SEEK"   ' state is not "paused" yet
            m.scrubTimer.control = "stop"
        end if
        return true
    end if
    return false
end function

sub drawScrub()
    d = scrubDuration()
    if m.scrubPos < 0 then m.scrubPos = 0
    if d > 0 and m.scrubPos > d - 2 then m.scrubPos = d - 2
    frac = 0
    if d > 0 then frac = m.scrubPos / d
    played = 0
    if d > 0 then played = m.video.position / d
    x = Int(1120 * frac)
    m.top.findNode("scrubFill").width = x
    m.top.findNode("scrubPlayed").width = Int(1120 * played)
    m.top.findNode("scrubHead").translation = [80 + x - 3, 658]
    m.top.findNode("scrubPos").text = FmtTime(m.scrubPos)
    m.top.findNode("scrubDur").text = FmtTime(d)
    m.top.findNode("scrubTitle").text = AnyToStr(m.pb.title)
    ends = ""
    if d > 0 and d - m.scrubPos > 0 then
        ends = "ENDS " + EndsAt(d - m.scrubPos)
        if m.scrubbing then ends = "PLAY FROM HERE   ·   " + ends
    end if
    m.top.findNode("scrubEnds").text = ends
    tr = m.pb.trick
    hasThumb = m.scrubbing and tr <> invalid and AnyToNum(tr.interval) > 0
    m.scrubThumbBox.visible = hasThumb
    if hasThumb then
        idx = Int(m.scrubPos / AnyToNum(tr.interval))
        if idx > AnyToNum(tr.count) - 1 then idx = AnyToNum(tr.count) - 1
        m.scrubThumb.uri = AnyToStr(tr.base) + Right("0000" + idx.ToStr(), 5) + ".jpg"
        tx = 80 + x - 160
        if tx < 40 then tx = 40
        if tx > 1280 - 360 then tx = 1280 - 360
        m.scrubThumbBox.translation = [tx, 430]
        m.top.findNode("scrubTime").text = FmtTime(m.scrubPos)
    end if
    if m.scrubbing then
        m.top.findNode("scrubHint").text = "LEFT / RIGHT  SEEK   ·   OK  PLAY FROM HERE   ·   BACK  CANCEL"
        m.scrubTimer.control = "stop"
    else if m.barHold = true then
        m.top.findNode("scrubHint").text = "PAUSED   ·   OK  PLAY   ·   LEFT / RIGHT  SEEK"
    else
        m.top.findNode("scrubHint").text = "PLAY / PAUSE  PAUSE   ·   LEFT / RIGHT  SEEK"
    end if
    m.video.enableUI = false            ' no built-in pause screen / trickplay bar under the NEXUS one
    m.scrub.visible = true
end sub

function scrubDuration() as Float
    d = m.video.duration
    if d = invalid or d <= 0 then d = AnyToNum(m.pb.duration)
    return d
end function

' the bar (position, time left, ends at) for 3 s while the video plays: OK, start / resume, unpause
sub showInfoBar(at as Dynamic, secs = 3.0 as Float)
    if not canScrub() then return
    m.scrubTimer.duration = secs
    m.barHold = false
    m.scrubPos = AnyToNum(at)
    drawScrub()
    m.top.findNode("scrubHint").text = "PLAY / PAUSE  PAUSE   ·   LEFT / RIGHT  SEEK"   ' playing (state may still say paused)
    m.scrubTimer.control = "stop"
    m.scrubTimer.control = "start"
end sub

' hide the NEXUS bar and give the built-in UI (buffering spinner) back to the Video node
sub hideScrubBar()
    m.scrub.visible = false
    m.video.enableUI = true
end sub

sub stopScrubHold()
    m.holdKey = ""
    m.scrubHoldTimer.control = "stop"
end sub

' fires every 0.15 s while a seek key is held: waits 0.45 s, then speeds up (10s, 30s, 60s, 120s steps)
sub onScrubHold()
    if m.holdKey = "" or not m.scrubbing then
        stopScrubHold()
        return
    end if
    m.holdTicks = m.holdTicks + 1
    if m.holdTicks < 3 then return
    st = 10
    if m.holdTicks > 12 then st = 30
    if m.holdTicks > 24 then st = 60
    if m.holdTicks > 40 then st = 120
    if m.holdBig then st = st * 3
    before = m.scrubPos
    m.scrubPos = m.scrubPos + m.holdDir * st
    drawScrub()
    if m.scrubPos = before then stopScrubHold()      ' reached the start or the end
end sub

sub hideScrub()
    stopScrubHold()
    m.scrubbing = false
    m.barHold = false                   ' every way out of seeking plays on (OK / PLAY from here, BACK)
    hideScrubBar()
    m.scrubTimer.control = "stop"
end sub

sub onScrubIdle()
    ' timed bar (OK, finished seek, unpause, start): always hides, even if the player still reports "paused"
    if not m.scrubbing and m.barHold <> true then hideScrubBar()
end sub

' ================================================================ up next (autoplay next episode)
sub resetUpNext()
    m.upNextInfo = invalid
    m.upNextCancelled = false
    m.upNextEnd = 0
    m.upNextSpan = 15
    if m.upNext <> invalid then m.upNext.visible = false
    if m.upNextTimer <> invalid then m.upNextTimer.control = "stop"
end sub

sub checkUpNext(p as Dynamic)
    if m.pb = invalid or m.pb.next = invalid or m.upNextCancelled or m.upNext.visible then return
    d = scrubDuration()
    if d > 60 and p >= d - 15 and p < d then
        m.upNextInfo = m.pb.next
        showUpNext(d - p)
    end if
end sub

' secs: how long until the next episode starts
sub showUpNext(secs as Dynamic)
    m.upNextInfo = m.pb.next
    if m.upNextInfo = invalid then return
    m.top.findNode("unThumb").uri = AnyToStr(m.upNextInfo.thumb)
    m.top.findNode("unLabel").text = AnyToStr(m.upNextInfo.label)
    m.upNextSpan = secs
    m.upNextClock = CreateObject("roTimespan")
    m.upNextEnd = secs
    m.upNext.visible = true
    m.upNextTimer.control = "start"
    onUpNextTick()
end sub

sub onUpNextTick()
    if not m.upNext.visible then return
    left = m.upNextEnd - m.upNextClock.TotalMilliseconds() / 1000.0
    if m.mode = "content" then
        d = scrubDuration()
        left = d - m.video.position          ' follow the video while the credits play
        if m.video.state = "paused" then m.upNextClock.Mark()
    end if
    if left < 0 then left = 0
    m.top.findNode("unCount").text = "PLAYING IN " + Int(left + 0.99).ToStr()
    span = m.upNextSpan
    if span <= 0 then span = 1
    w = Int(404 * (1 - left / span))
    if w < 0 then w = 0
    if w > 404 then w = 404
    m.top.findNode("unProgress").width = w
    if m.mode = "done" and left <= 0 then playNext()
end sub

sub cancelUpNext()
    m.upNextCancelled = true
    m.upNext.visible = false
    m.upNextTimer.control = "stop"
end sub

sub playNext()
    n = m.upNextInfo
    if n = invalid then n = m.pb.next
    m.upNext.visible = false
    m.upNextTimer.control = "stop"
    if n = invalid then
        m.top.closed = true
        return
    end if
    if m.mode = "content" then
        reportWatch(scrubDuration(), true)      ' skipped the credits: this episode counts as finished
        ProgressRemove(AnyToStr(m.req.id))
        EpProgSet(AnyToStr(m.req.id), AnyToStr(m.req.episodeId), invalid)
    end if
    stopPip()
    hideSub()
    m.mode = "loading"
    m.video.control = "stop"
    m.subTracks = []
    m.subIndex = -1
    m.cues = []
    m.cueShown = -1
    r = {}
    r.Append(m.req)
    r.AddReplace("episodeId", AnyToStr(n.episodeId))
    r.AddReplace("episodeLabel", "S" + AnyToStr(n.season) + "E" + AnyToStr(n.episode))
    r.AddReplace("position", 0)
    r.AddReplace("noSting", true)               ' the sting plays when a title is started, not between episodes
    m.top.request = r
end sub

' ---------------------------------------------------------------- network buffer + Wi-Fi telemetry
sub resetNet()
    m.segs = []
    m.bufEnd = -1
    m.lastSegH = 0
    m.switches = 0
    m.netSent = 0
    m.lastNetInfo = -100000
end sub

' One HLS segment finished downloading. Roku reports its size and download time, so we know the
' real Wi-Fi speed per segment, and how far ahead of the playhead the player has buffered.
sub onSegment()
    d = m.video.downloadedSegment
    if d = invalid then return
    st = AnyToNum(d.SegStartTime)
    dur = 6.0
    url = AnyToStr(d.SegUrl)
    rx = CreateObject("roRegex", "seg(\d+)\.m4s", "")
    mt = rx.Match(url)
    if mt.Count() > 1 then
        st = (Val(mt[1]) - 1) * dur                ' NEXUS ladders: 6 s segments, numbered from 1
    else if st > 100000 then
        st = st / 1000                              ' some players report milliseconds
    end if
    segType = Int(AnyToNum(d.SegType))              ' 0 muxed, 1 audio, 2 video, 3 captions
    isAudio = (segType = 1 or Instr(1, url, "/audio/") > 0)
    if not isAudio and (st + dur > m.bufEnd or st + dur < m.video.position) then m.bufEnd = st + dur
    h = Int(AnyToNum(d.Height))
    if isAudio then h = 0
    if h > 0 and m.lastSegH > 0 and h <> m.lastSegH then m.switches = m.switches + 1
    if h > 0 then m.lastSegH = h
    if m.segs.Count() < 40 then
        m.segs.Push({ "seq": AnyToNum(d.SegSequence), "bytes": AnyToNum(d.SegSize), "ms": AnyToNum(d.DownloadDuration),
                      "bps": AnyToNum(d.SegBitrateBps), "height": h, "start": st, "type": segType, "audio": isAudio, "status": AnyToStr(d.Status) })
    end if
end sub

' seconds of video downloaded ahead of the playhead (HLS only; -1 = unknown)
function BufferAhead() as Float
    if m.bufEnd < 0 then return -1
    a = m.bufEnd - m.video.position
    if a < 0 then a = 0
    return a
end function

function BufferText() as String
    v = m.video
    bs = v.bufferingStatus
    if v.state = "buffering" and bs <> invalid and bs.percentage <> invalid then return "refilling  " + AnyToStr(bs.percentage) + "%"
    a = BufferAhead()
    if a >= 0 then return Str(Int(a * 10) / 10.0).Trim() + " s ahead  (network, device)"
    ' single files: Roku reports no level; the CDN knows how far into the file it has sent
    fmt = ""
    if v.content <> invalid then fmt = LCase(AnyToStr(v.content.streamFormat))
    st = m.cdnStream
    if (fmt = "mp4" or fmt = "mkv") and st <> invalid and AnyToNum(st.size) > 0 and AnyToNum(v.duration) > 0 then
        a = AnyToNum(st.pos) / AnyToNum(st.size) * AnyToNum(v.duration) - AnyToNum(v.position)
        if a < 0 then a = 0
        return Str(Int(a * 10) / 10.0).Trim() + " s ahead  (CDN estimate)"
    end if
    if fmt = "hls" and m.cdnHlsEnd <> invalid and m.cdnHlsEnd > 0 then
        a = m.cdnHlsEnd - AnyToNum(v.position)
        if a < 0 then a = 0
        return Str(Int(a * 10) / 10.0).Trim() + " s ahead  (CDN estimate)"
    end if
    if fmt = "hls" and m.statsClock.TotalMilliseconds() - m.playStartMs > 15000 then return "not reported by this player"
    if fmt = "hls" then return "measuring…"
    return "n/a"
end function

' Every 5 s while the player is open: what the TV sees on its Wi-Fi -> CDN Monitor tab
sub sendTelemetry(final = "" as Dynamic)
    if m.req = invalid then return
    isFinal = (type(final) = "roString" or type(final) = "String")
    if not isFinal and (m.mode = "closing" or m.mode = "done" or m.mode = "idle") then
        m.netTimer.control = "stop"
        return
    end if
    v = m.video
    t = { "device": m.global.viewerId, "name": AnyToStr(m.global.viewerName), "mode": m.mode, "state": AnyToStr(v.state),
          "position": AnyToNum(v.position), "duration": AnyToNum(v.duration), "rebuffers": m.rebuffers, "ttffms": m.ttff,
          "switches": m.switches, "bufferahead": BufferAhead(), "segments": m.segs }
    if isFinal then
        if final <> "" then t["state"] = final
    end if
    stall = m.stallMs
    if m.stallStart >= 0 then stall = stall + (m.statsClock.TotalMilliseconds() - m.stallStart)
    t["stallms"] = stall
    if v.content <> invalid then
        t["format"] = AnyToStr(v.content.streamFormat)
        t["title"] = AnyToStr(v.content.title)
        t["url"] = AnyToStr(v.content.url)
    end if
    bs = v.bufferingStatus
    if bs <> invalid and bs.percentage <> invalid then t["bufferpct"] = AnyToNum(bs.percentage)
    lv = VideoLevel()
    t["height"] = lv.height
    t["width"] = lv.width
    t["levelbps"] = lv.bps
    si = v.streamInfo
    if si <> invalid then
        t["measuredbps"] = AnyToNum(si.measuredBitrate)
        t["streambps"] = AnyToNum(si.streamBitrate)
        if si.isUnderrun <> invalid then t["underrun"] = (si.isUnderrun = true)
    end if
    ' the Wi-Fi link itself, every 30 s (SSID, band / protocol, signal, quality)
    now = m.statsClock.TotalMilliseconds()
    if now - m.lastNetInfo > 30000 then
        m.lastNetInfo = now
        if FindMemberFunction(m.di, "GetConnectionInfo") <> invalid then t["net"] = m.di.GetConnectionInfo()
        t["model"] = m.di.GetModel()
        if FindMemberFunction(m.di, "GetModelDisplayName") <> invalid then t["modelname"] = m.di.GetModelDisplayName()
        if FindMemberFunction(m.di, "GetOSVersion") <> invalid then t["os"] = m.di.GetOSVersion()
        if FindMemberFunction(m.di, "GetLinkStatus") <> invalid then t["link"] = m.di.GetLinkStatus()
    end if
    m.segs = []
    m.netTask = ApiPost("/api/telemetry", t)
end sub

' The HLS level playing now. With audio as its own rendition, streamingSegment can describe the
' audio segment (no size), so fall back to the last downloaded video segment and the ladder's bit rate.
function VideoLevel() as Object
    out = { height: 0, width: 0, bps: 0, src: "device" }
    seg = m.video.streamingSegment
    if seg <> invalid and AnyToNum(seg.height) > 0 then
        out.height = Int(AnyToNum(seg.height))
        out.width = Int(AnyToNum(seg.width))
        out.bps = AnyToNum(seg.segBitrateBps)
    else if m.lastSegH > 0 then
        out.height = m.lastSegH
    else if m.cdnLevelH <> invalid and m.cdnLevelH > 0 then
        out.height = m.cdnLevelH                    ' the level the CDN is sending this TV
        out.src = "CDN"
    end if
    if out.height > 0 and m.pb <> invalid and m.pb.adaptive <> invalid and m.pb.adaptive.levels <> invalid then
        for each lv in m.pb.adaptive.levels
            if Int(AnyToNum(lv.height)) = out.height then
                if out.width = 0 then out.width = Int(AnyToNum(lv.width))
                if out.bps = 0 or out.bps < 400000 then out.bps = AnyToNum(lv.bandwidth)
            end if
        end for
    end if
    return out
end function


' The opening frame has been on screen for a moment: jump to where the programme is "now". The frame stays up
' while the stream buffers there, so no spinner is shown for this jump.
sub endOpening()
    if not m.opening or m.mode <> "content" then return
    m.opening = false
    if m.video.bufferingBar <> invalid then m.video.bufferingBar.visible = false
    m.video.mute = false
    m.video.seek = fastPosition()
end sub
