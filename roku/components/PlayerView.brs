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
    m.pipCount = m.top.findNode("pipCount")
    m.pipName = m.top.findNode("pipName")
    SetFont(m.pipCount, 14, true)
    SetFont(m.pipName, 13)
    m.pipTimer = m.top.findNode("pipTimer")
    m.pipTimer.observeField("fire", "onPipTick")
    m.pipActive = false
    m.adFormat = "break"
    m.pipSize = 25
    m.subBottom = 650
    m.statsPanel = m.top.findNode("stats")
    m.statsKeys = m.top.findNode("statsKeys")
    m.statsVals = m.top.findNode("statsVals")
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
    m.mode = "idle"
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
    m.scrubTimer = m.top.findNode("scrubTimer")
    m.scrubTimer.observeField("fire", "onScrubIdle")
    m.scrubbing = false
    m.scrubClock = CreateObject("roTimespan")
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
    showMsg("Loading…")
    if m.req.mode = "fast" then
        m.fastChannels = m.req.channels
        m.fastIndex = Int(AnyToNum(m.req.index))
        if m.fastChannels = invalid then m.fastChannels = [m.req.channelId]
        tuneFast(false)
    else if m.req.mode = "live" then
        m.tasks.Push(ApiGet("/api/live/" + m.req.liveId, "onLiveInfo"))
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
    ads = r.ads
    if ads <> invalid and ads.format <> invalid then m.adFormat = ads.format
    if ads <> invalid and ads.pipSize <> invalid then m.pipSize = AnyToNum(ads.pipSize)
    if ads <> invalid and ads.enabled = true then
        if m.adFormat = "pip" and ads.preroll <> invalid and ads.preroll.Count() > 0 then
            ' PIP: the "pre-roll" appears a few seconds into the title instead of before it
            m.midrolls.Push({ offset: m.resumeAt + 4, ads: ads.preroll, done: false })
            ads.preroll = []
        end if
        if ads.midrolls <> invalid then
            for each b in ads.midrolls
                ' skip breaks that lie before the resume point
                if AnyToNum(b.offset) > m.resumeAt + 1 then m.midrolls.Push({ offset: AnyToNum(b.offset), ads: b.ads, done: false })
            end for
        end if
        if ads.preroll <> invalid and ads.preroll.Count() > 0 then
            startAdPod(ads.preroll)
            return
        end if
    end if
    playContent(m.resumeAt)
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
    updateAdLabel(0)
    playNode(c)
end sub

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
    m.seekTarget = AnyToNum(atPos)
    m.contentStarted = false
    c = CreateObject("roSGNode", "ContentNode")
    c.url = m.pb.url
    c.streamFormat = AnyToStr(m.pb.streamFormat)
    c.title = AnyToStr(m.pb.title)
    if m.seekTarget > 1 then c.playStart = Int(m.seekTarget)
    m.video.enableTrickPlay = false        ' NEXUS draws its own scrub bar with thumbnail previews
    m.video.trickPlayBarVisibilityAuto = false
    showMsg("")
    playNode(c)
end sub

sub playNode(c as Object)
    m.playStartMs = m.statsClock.TotalMilliseconds()
    m.stallStart = -1
    m.video.control = "stop"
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
            if m.seekTarget > 3 and m.video.position < m.seekTarget - 3 then m.video.seek = m.seekTarget
        end if
    else if s = "finished" then
        if m.mode = "ad" then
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
        if m.mode = "ad" then
            ' a broken ad must never block the title
            m.podIndex = m.podIndex + 1
            playCurrentAd()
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
    if m.mode = "ad" then
        updateAdLabel(p)
    else if m.mode = "content" and m.contentStarted then
        due = invalid
        for each b in m.midrolls
            if not b.done and p >= b.offset then
                b.done = true          ' if the viewer seeks past several breaks, only the last one plays
                due = b
            end if
        end for
        if due <> invalid and due.ads <> invalid and due.ads.Count() > 0 and m.adFormat = "pip" then
            startPip(due.ads)                     ' title keeps playing full-screen
        else if due <> invalid and due.ads <> invalid and due.ads.Count() > 0 then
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
        return
    end if
    if Abs(p - m.lastReported) >= 30 then reportWatch(p, false)
    ProgressSet(AnyToStr(m.req.id), {
        item: m.req.item, episodeId: AnyToStr(m.req.episodeId), episodeLabel: AnyToStr(m.req.episodeLabel),
        position: p, duration: d, updated: NowSecs()
    })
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

sub track(ev as String)
    ad = m.pod[m.podIndex]
    if ad = invalid then return
    m.tasks.Push(ApiPost("/api/track", { event: ev, adId: ad.id, titleId: AnyToStr(m.req.id) }))
    if m.tasks.Count() > 12 then m.tasks.Shift()
end sub

sub showMsg(text as String)
    m.msg.text = text
    m.msg.visible = (text <> "")
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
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
    if handleScrubKey(key) then return true
    if key = "back" then
        m.statsTimer.control = "stop"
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
            tuneFast(false)
            return true
        else if key = "OK" and m.mode = "content" then
            showBanner()
            return true
        end if
    end if
    if key = "options" and m.mode <> "live" then
        cycleSubtitles()
        return true
    end if
    if m.mode = "ad" then return true          ' no skipping/seeking during ads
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
    m.tasks.Push(ApiGet("/api/fast/tune/" + id, "onFastTune", { break: brk }))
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
    m.fastOffset = AnyToNum(r.offset)
    m.pb = { url: r.program.url, streamFormat: "mp4", duration: r.program.duration,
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
    m.top.findNode("bnName").text = UCase(AnyToStr(r.channel.name)) + "   ·   RETRO TV"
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
    m.static.visible = true
    if m.fastChannels <> invalid then
        m.staticCh.text = "CH " + Pad2(m.fastIndex + 1)
        m.staticCh.visible = true
    end if
end sub

sub hideStatic()
    m.static.visible = false
    m.staticCh.visible = false
end sub

' ---------------------------------------------------------------- picture-in-picture ads
' Roku has one video decoder, so the ad is a silent 10 fps flip-book of sprite sheets made by the CDN.
sub startPip(pod as Object)
    m.pipPod = []
    for each ad in pod
        if ad.pip <> invalid and ad.pip.sheets <> invalid and ad.pip.sheets.Count() > 0 then m.pipPod.Push(ad)
    end for
    if m.pipPod.Count() = 0 then return
    m.pipIndex = 0
    showPipAd()
end sub

sub showPipAd()
    ad = m.pipPod[m.pipIndex]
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
    m.pipName.translation = [w - 400, -24]
    m.pipName.text = "Advertisement  ·  " + AnyToStr(ad.name)
    m.pipSheets.removeChildrenIndex(m.pipSheets.getChildCount(), 0)
    m.pipPosters = []
    cols = Int(AnyToNum(meta.cols))
    rows = Int(AnyToNum(meta.rows))
    for each url in meta.sheets
        p = m.pipSheets.createChild("Poster")
        p.width = cols * w
        p.height = rows * h
        p.loadDisplayMode = "scaleToFill"
        p.uri = url
        p.visible = false
        m.pipPosters.Push(p)
    end for
    m.pipFrameNo = 0
    m.pipTimer.duration = 1.0 / AnyToNum(meta.fps)
    m.subBottom = 720 - h - 70                     ' keep subtitles clear of the PIP window
    m.cueShown = -1
    drawPipFrame()
    m.pip.visible = true
    m.pipActive = true
    m.pipTimer.control = "start"
    m.tasks.Push(ApiPost("/api/track", { event: "impression", adId: ad.id, titleId: AnyToStr(m.req.id) }))
    m.adsServed = m.adsServed + 1
end sub

sub drawPipFrame()
    meta = m.pipMeta
    per = Int(AnyToNum(meta.perSheet))
    cols = Int(AnyToNum(meta.cols))
    sheet = Int(m.pipFrameNo / per)
    idx = m.pipFrameNo MOD per
    for k = 0 to m.pipPosters.Count() - 1
        m.pipPosters[k].visible = (k = sheet)
    end for
    if sheet < m.pipPosters.Count() then
        m.pipPosters[sheet].translation = [-(idx MOD cols) * m.pipW, -Int(idx / cols) * m.pipH]
    end if
    remain = (AnyToNum(meta.frames) - m.pipFrameNo) / AnyToNum(meta.fps)
    if remain < 0 then remain = 0
    label = "AD  " + FmtTime(remain + 0.99)
    if m.pipPod.Count() > 1 then label = "AD " + AnyToStr(m.pipIndex + 1) + "/" + AnyToStr(m.pipPod.Count()) + "  " + FmtTime(remain + 0.99)
    m.pipCount.text = label
end sub

sub onPipTick()
    if not m.pipActive then return
    m.pipFrameNo = m.pipFrameNo + 1
    if m.pipFrameNo >= Int(AnyToNum(m.pipMeta.frames)) then
        ad = m.pipPod[m.pipIndex]
        m.tasks.Push(ApiPost("/api/track", { event: "complete", adId: ad.id, titleId: AnyToStr(m.req.id) }))
        m.pipIndex = m.pipIndex + 1
        if m.pipIndex < m.pipPod.Count() then
            showPipAd()
        else
            stopPip()
        end if
        return
    end if
    drawPipFrame()
end sub

sub stopPip()
    m.pipTimer.control = "stop"
    m.pipActive = false
    m.pip.visible = false
    m.subBottom = 650
    m.cueShown = -1
    if m.pipSheets <> invalid then m.pipSheets.removeChildrenIndex(m.pipSheets.getChildCount(), 0)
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
    if seg <> invalid and seg.width <> invalid and AnyToNum(seg.width) > 0 then res = AnyToStr(seg.width) + "×" + AnyToStr(seg.height) + "  (device)"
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

    ' --- bitrates
    rendition = "n/a"
    if seg <> invalid and seg.segBitrateBps <> invalid and AnyToNum(seg.segBitrateBps) > 0 then rendition = fmtRate(seg.segBitrateBps) + "  (device)"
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
    buf = "n/a"
    bs = v.bufferingStatus
    if bs <> invalid and bs.percentage <> invalid then buf = AnyToStr(bs.percentage) + "%"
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
        for each b in m.midrolls
            if not b.done and (nxt = invalid or b.offset < nxt) then nxt = b.offset
        end for
        ads = UCase(m.adFormat)
        if nxt <> invalid then ads = ads + "   ·   next " + FmtTime(nxt) else ads = ads + "   ·   no more breaks"
        ads = ads + "   ·   served " + AnyToStr(m.adsServed)
    end if
    subs = "off"
    if m.subIndex >= 0 and m.subIndex < m.subTracks.Count() then subs = AnyToStr(m.subTracks[m.subIndex].label) + "  (" + AnyToStr(m.cues.Count()) + " cues)"
    if m.subTracks.Count() = 0 then subs = "none"

    keys = ["RESOLUTION", "CODECS", "FORMAT", "BITRATE", "THROUGHPUT", "BUFFER", "STARTUP", "SOURCE", "PLAYBACK", "ADS", "SUBTITLES"]
    vals = [res, codecs, fmt, rendition, thr, buf, startup, src, posTxt, ads, subs]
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
    if r = invalid or r.streams = invalid then return
    url = ""
    if m.video.content <> invalid then url = AnyToStr(m.video.content.url)
    for each st in r.streams
        if Instr(1, url, AnyToStr(st.resource)) > 0 then
            m.cdnStream = st
            exit for
        end if
    end for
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
        return true
    end if
    if m.scrubbing and (key = "OK" or key = "play") then
        target = m.scrubPos
        hideScrub()
        m.video.seek = target
        m.video.control = "resume"
        return true
    end if
    if key = "play" or key = "OK" then
        if m.video.state = "paused" then
            m.scrub.visible = false
            m.video.control = "resume"
        else
            m.video.control = "pause"
            m.scrubPos = m.video.position
            drawScrub()                 ' paused: show where we are (no auto-hide)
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
    else
        m.top.findNode("scrubHint").text = "PAUSED   ·   OK  PLAY   ·   LEFT / RIGHT  SEEK"
    end if
    m.scrub.visible = true
end sub

function scrubDuration() as Float
    d = m.video.duration
    if d = invalid or d <= 0 then d = AnyToNum(m.pb.duration)
    return d
end function

sub hideScrub()
    m.scrubbing = false
    m.scrub.visible = false
    m.scrubTimer.control = "stop"
end sub

sub onScrubIdle()
    if not m.scrubbing and m.video.state <> "paused" then m.scrub.visible = false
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
    m.top.request = r
end sub
