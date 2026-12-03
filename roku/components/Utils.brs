' Shared helpers (included by components via <script uri="pkg:/components/Utils.brs"/>)

' ---- Bauhaus / muted dark beige palette
function Theme() as Object
    return {
        bg: "0x1E1B17FF", side: "0x24201BFF", panel: "0x2A2620FF", surface: "0x353029FF",
        surfaceHi: "0x433C33FF", line: "0x4A4238FF", text: "0xE8DFCFFF", muted: "0xA39883FF",
        dim: "0x6F6657FF", ochre: "0xC8A45CFF", red: "0xB4553CFF", blue: "0x46637FFF",
        olive: "0x7A7A52FF", dark: "0x1E1B17FF"
    }
end function

sub SetFont(label as Object, size as Integer, bold = false as Boolean)
    if bold then
        label.font = "font:MediumBoldSystemFont"
    else
        label.font = "font:MediumSystemFont"
    end if
    label.font.size = size
end sub

function AnyToStr(v as Dynamic) as String
    if v = invalid then return ""
    t = type(v)
    if t = "String" or t = "roString" then return v
    if t = "Integer" or t = "roInt" or t = "roInteger" or t = "LongInteger" or t = "roLongInteger" then return v.ToStr()
    if t = "Float" or t = "roFloat" or t = "Double" or t = "roDouble" then
        if v = Int(v) then return Int(v).ToStr()
        return Str(v).Trim()
    end if
    if t = "Boolean" or t = "roBoolean" then
        if v then return "true"
        return "false"
    end if
    return ""
end function

function AnyToNum(v as Dynamic) as Float
    if v = invalid then return 0
    t = type(v)
    if t = "String" or t = "roString" then return Val(v)
    if t = "Boolean" or t = "roBoolean" then return 0
    return v
end function

function JoinArr(arr as Dynamic, sep as String) as String
    out = ""
    if arr = invalid then return out
    for each s in arr
        if out <> "" then out = out + sep
        out = out + AnyToStr(s)
    end for
    return out
end function

function Pad2(n as Integer) as String
    if n < 10 then return "0" + n.ToStr()
    return n.ToStr()
end function

function FmtTime(secs as Dynamic) as String
    s = Int(AnyToNum(secs))
    if s < 0 then s = 0
    h = Int(s / 3600)
    mi = Int((s MOD 3600) / 60)
    se = s MOD 60
    if h > 0 then return h.ToStr() + ":" + Pad2(mi) + ":" + Pad2(se)
    return mi.ToStr() + ":" + Pad2(se)
end function

' "2012  ·  12 min  ·  PG-13  ·  6.6/10"
function MetaLine(it as Object) as String
    parts = []
    y = AnyToStr(it.year)
    if y <> "" then parts.Push(y)
    if it.type = "series" then
        parts.Push("Series")
    else if AnyToNum(it.runtime) > 0 then
        parts.Push(AnyToStr(it.runtime) + " min")
    end if
    r = AnyToStr(it.rating)
    if r <> "" then parts.Push(r)
    s = AnyToStr(it.imdb)
    if s <> "" then parts.Push(s + "/10")
    res = AnyToStr(it.resolution)
    if res <> "" then parts.Push(res)
    return JoinArr(parts, "   ·   ")
end function

' MetaLine with the IMDb badge right after the score: "1946  ·  94 min  ·  PG  ·  6.9/10 [IMDb]  ·  4k".
' `lbl` holds the text up to the score; a badge Poster and a second Label (same font and colour) are
' created next to it the first time and moved to follow the first label's text.
sub SetMeta(lbl as Object, it as Object)
    sep = "   ·   "
    score = AnyToStr(it.imdb)
    noScore = {}
    for each k in it
        if LCase(k) <> "imdb" then noScore[k] = it[k]
    end for
    full = MetaLine(noScore)
    parent = lbl.getParent()
    badge = parent.findNode(lbl.id + "Imdb")
    tail = parent.findNode(lbl.id + "Score")
    if badge = invalid then
        badge = parent.createChild("Poster")
        badge.id = lbl.id + "Imdb"
        badge.uri = "pkg:/images/imdb.png"
        badge.width = 46
        badge.height = 22
        tail = parent.createChild("Label")
        tail.id = lbl.id + "Score"
        tail.color = lbl.color
        tail.font = lbl.font
    end if
    if score = "" then
        lbl.text = full
        badge.visible = false
        tail.visible = false
        return
    end if
    ' split the line where the score belongs: after year / runtime / age rating, before resolution
    res = AnyToStr(it.resolution)
    lead = full
    after = ""
    if res <> "" and Right(full, Len(res)) = res then
        lead = Left(full, Len(full) - Len(res) - Len(sep))
        after = sep + res
    end if
    if lead <> "" then lead = lead + sep
    lbl.text = lead + score + "/10"
    w0 = lbl.width
    lbl.width = 0                                    ' 0 = size to the text, so we can measure it
    tw = lbl.boundingRect().width
    th = lbl.boundingRect().height
    lbl.width = w0
    x = lbl.translation[0] + tw + 8
    y = lbl.translation[1]
    if th <= 0 then th = 24
    badge.translation = [x, y + Int((th - 22) / 2)]
    tail.text = after
    tail.translation = [x + 46, y]
    badge.visible = true
    tail.visible = (after <> "")
end sub

' Small copy of a catalog item used for continue-watching records & requests
function LightItem(it as Object) as Object
    out = {}
    for each k in ["id", "type", "title", "year", "runtime", "rating", "imdb", "poster", "backdrop", "description", "genres", "tags"]
        if it[k] <> invalid then out[k] = it[k]
    end for
    return out
end function

' Build a ContentNode for RowList / MarkupGrid items
function MakeItemNode(parent as Object, it as Object) as Object
    n = parent.CreateChild("ContentNode")
    n.addFields({ raw: it, progress: 0.0, itemType: AnyToStr(it.type), badge: "" })
    n.title = AnyToStr(it.title)
    n.HDPosterUrl = AnyToStr(it.poster)
    n.description = AnyToStr(it.description)
    return n
end function

' ---- continue watching (device registry)
function ProgressLoad() as Object
    sec = CreateObject("roRegistrySection", "nexus")
    if sec.Exists("progress") then
        j = ParseJson(sec.Read("progress"))
        if j <> invalid and type(j) = "roAssociativeArray" then return j
    end if
    return {}
end function

sub ProgressSave(all as Object)
    sec = CreateObject("roRegistrySection", "nexus")
    sec.Write("progress", FormatJson(all))
    sec.Flush()
end sub

sub ProgressSet(id as String, data as Object)
    all = ProgressLoad()
    all[id] = data
    ProgressSave(all)
end sub

sub ProgressRemove(id as String)
    all = ProgressLoad()
    if all.DoesExist(id) then
        all.Delete(id)
        ProgressSave(all)
    end if
end sub

' newest first
function ProgressList() as Object
    all = ProgressLoad()
    list = []
    for each k in all
        r = all[k]
        if r <> invalid and r.item <> invalid then list.Push(r)
    end for
    list.SortBy("updated", "r")
    return list
end function

function NowSecs() as Integer
    d = CreateObject("roDateTime")
    return d.AsSeconds()
end function

' Start an HTTP request in a background Task. cb receives the roSGNodeEvent.
function ApiGet(path as String, cb as String, query = invalid as Dynamic) as Object
    t = CreateObject("roSGNode", "ApiTask")
    t.url = m.global.cdn + path
    if query <> invalid then t.query = query
    t.observeField("response", cb)
    t.control = "run"
    return t
end function

function ApiPost(path as String, body as Object) as Object
    t = CreateObject("roSGNode", "ApiTask")
    t.url = m.global.cdn + path
    t.method = "POST"
    t.body = FormatJson(body)
    t.control = "run"
    return t
end function

' ---- subtitle preferences (device registry)
function SubsEnabled() as Boolean
    sec = CreateObject("roRegistrySection", "nexus")
    return sec.Read("subsOn") = "1"
end function

sub SetSubsEnabled(enabled as Boolean)
    sec = CreateObject("roRegistrySection", "nexus")
    if enabled then
        sec.Write("subsOn", "1")
    else
        sec.Write("subsOn", "0")
    end if
    sec.Flush()
end sub

function SubsLanguage() as String
    sec = CreateObject("roRegistrySection", "nexus")
    return sec.Read("subsLabel")
end function

sub SetSubsLanguage(label as String)
    sec = CreateObject("roRegistrySection", "nexus")
    sec.Write("subsLabel", label)
    sec.Flush()
end sub

' Full-URL GET (for URLs the CDN hands back, e.g. subtitle cue lists)
function ApiGetUrl(url as String, cb as String) as Object
    t = CreateObject("roSGNode", "ApiTask")
    t.url = url
    t.observeField("response", cb)
    t.control = "run"
    return t
end function

' Epoch seconds without float rounding (Float only has ~7 significant digits = ±2 min at 2026 timestamps)
function EpochOf(v as Dynamic) as Integer
    if v = invalid then return 0
    t = type(v)
    if t = "Integer" or t = "roInt" or t = "roInteger" then return v
    if t = "LongInteger" or t = "roLongInteger" or t = "Double" or t = "roDouble" or t = "Float" or t = "roFloat" then return Int(v)
    if t = "String" or t = "roString" then return v.ToInt()
    return 0
end function

' Key hints with remote-button symbols. The Roku system font has no ✱ ◀ ▶ ▲ ▼ ‖ glyphs (it draws boxes;
' the simulator borrows a Mac font, so it hides this), so the symbols are images. parts: text, "@name" for
' pkg:/images/glyph-<name>.png, or "|" for a wide gap. The line replaces lbl (hidden) in its place and width,
' aligned "left", "center" or "right"; same key = redraw in place. Returns the Group (show / hide that).
function IconLine(key as String, lbl as Object, parts as Object, size as Integer, bold as Boolean, align as String) as Object
    if m.iconLines = invalid then m.iconLines = {}
    p = m.iconLines[key]
    if p <> invalid and not lbl.isSameNode(p.lbl) then p = invalid     ' a rebuilt screen: start afresh
    if p = invalid then
        g = lbl.getParent().createChild("Group")
        p = { g: g, lbl: lbl, x: lbl.translation[0], y: lbl.translation[1], w: lbl.width }
        m.iconLines[key] = p
        lbl.visible = false
    end if
    g = p.g
    g.removeChildrenIndex(g.getChildCount(), 0)
    wide = { playpause: true, rew: true, ffwd: true }
    h = Int(size * 1.1 + 0.5)                 ' the glyphs fill about 70% of their square
    lineH = Int(size * 1.3 + 0.5)
    items = []
    x = 0
    gapNext = 0
    for each s in parts
        if s = "|" then
            gapNext = 22
        else
            x = x + gapNext
            gapNext = 7
            if Left(s, 1) = "@" then
                name = Mid(s, 2)
                po = g.createChild("Poster")
                po.uri = "pkg:/images/glyph-" + name + ".png"
                po.height = h
                po.width = h
                if wide.DoesExist(name) then po.width = Int(h * 1.5 + 0.5)
                po.blendColor = lbl.color
                items.Push({ n: po, x: x, icon: true })
                x = x + po.width
            else
                la = g.createChild("Label")
                SetFont(la, size, bold)
                la.color = lbl.color
                la.text = s
                r = la.boundingRect()
                if r.height > 0 then lineH = r.height
                items.Push({ n: la, x: x, icon: false })
                x = x + r.width
            end if
        end if
    end for
    x0 = p.x
    if align = "center" then x0 = p.x + Int((p.w - x) / 2)
    if align = "right" then x0 = p.x + p.w - x
    for each it in items
        if it.icon then
            it.n.translation = [x0 + it.x, p.y + Int((lineH - h) / 2)]
        else
            it.n.translation = [x0 + it.x, p.y]
        end if
    end for
    return g
end function
