// Every movement as a function of one number: the seconds from midnight
// (negative before it). All screens and the website draw the same frame
// for the same number.
.pragma library

// the leaf falls like a real one: slow to let go, fast when it lands,
// then one small jump back
const FALL = 0.30
const JUMP = 0.13
const JUMP_DEGREES = 13

const ARRIVE = 0.22
const LEAVE = 0.28

// the year is a heavier turn than a second is
const YEAR_SLOWER = 1.5
// the paper jumps when the 7 lands
const PAPER = FALL * YEAR_SLOWER
const PAPER_LASTS = 3.0

// only when the new version waits on this PC
const OLD_VERSION = 2.7
const NEW_VERSION = 3.7

const END = 4.4
const END_WITH_VERSION = 5.7

// The angle of a leaf, 0 (up) to 180 (down), so long after it let go.
function angle(since, slower) {
    const s = since / (slower || 1)
    if (s <= 0)
        return 0
    if (s < FALL)
        return 180 * Math.pow(s / FALL, 2.3)
    const q = (s - FALL) / JUMP
    return q < 1 ? 180 - JUMP_DEGREES * Math.sin(Math.PI * q) : 180
}

function easeOut(p) {
    const q = Math.max(0, Math.min(1, p))
    return 1 - Math.pow(1 - q, 3)
}

function end(withVersion) {
    return withVersion ? END_WITH_VERSION : END
}

// How much of the plate is there, 0 to 1.
function presence(t, withVersion) {
    if (t < -10)
        return 0
    if (t < 0)
        return easeOut((t + 10) / ARRIVE)
    return 1 - easeOut((t - end(withVersion) + LEAVE) / LEAVE)
}

// The number in front: { from, to, since } of its last turn.
function count(t) {
    if (t >= 0)
        return { from: "1", to: "", since: t }
    const now = Math.min(10, Math.ceil(-t))
    return { from: now === 10 ? "10" : String(now + 1), to: String(now), since: now === 10 ? 0 : t + now }
}

// How open the number's place is, 1 to 0 after midnight.
function countRoom(t) {
    return 1 - easeOut((t - 0.30) / 0.45)
}

// One of the four leaves behind it: the year, then maybe the version.
// The version's leaves let go one after the other, 0.07 s apart.
function leaf(index, t, year, withVersion, oldVersion, newVersion) {
    const before = String(year - 1).charAt(index)
    const after = String(year).charAt(index)
    const turns = [{ at: 0, text: after, slower: YEAR_SLOWER }]
    if (withVersion) {
        turns.push({ at: OLD_VERSION + index * 0.07, text: versionLeaf(oldVersion, index), slower: 1.2 })
        turns.push({ at: NEW_VERSION + index * 0.07, text: versionLeaf(newVersion, index), slower: YEAR_SLOWER })
    }
    let from = before, now = { from: before, to: before, since: 0, slower: 1 }
    for (const turn of turns) {
        if (t < turn.at)
            break
        // a leaf that keeps its figure does not move
        now = turn.text === from ? { from: from, to: from, since: 0, slower: 1 }
                                 : { from: from, to: turn.text, since: t - turn.at, slower: turn.slower }
        from = turn.text
    }
    return now
}

// "4.0" on the two middle leaves: "4." and "0"
function versionLeaf(version, index) {
    const dot = version.indexOf(".")
    return index === 1 ? version.slice(0, dot + 1) : index === 2 ? version.slice(dot + 1) : ""
}

// The handful of paper, placed by hand: where it starts (px from the middle
// of the plate), how it is thrown (px/s), how fast it sinks in the end,
// its sway (px, turns/s), its spin (degrees/s), its size and its colour.
const PIECES = [
    { x: -30, vx: -210, vy: -560, sink:  92, sway: 11, beat: 0.9, spin:  150, w: 5, h:  9, c: 0 },
    { x: -22, vx: -330, vy: -430, sink: 104, sway:  8, beat: 1.2, spin: -210, w: 4, h: 10, c: 2 },
    { x: -14, vx: -120, vy: -690, sink:  84, sway: 13, beat: 0.7, spin:   90, w: 6, h:  7, c: 4 },
    { x:  -6, vx: -470, vy: -520, sink:  98, sway:  9, beat: 1.0, spin:  240, w: 5, h:  8, c: 1 },
    { x:   0, vx:  -40, vy: -610, sink: 110, sway: 10, beat: 1.1, spin: -120, w: 4, h:  9, c: 3 },
    { x:   8, vx:  130, vy: -540, sink:  90, sway: 12, beat: 0.8, spin:  180, w: 6, h:  8, c: 0 },
    { x:  16, vx: -250, vy: -740, sink:  88, sway: 14, beat: 0.6, spin:  -80, w: 5, h: 10, c: 2 },
    { x:  24, vx:   60, vy: -450, sink: 116, sway:  7, beat: 1.3, spin:  300, w: 4, h:  7, c: 1 },
    { x:  34, vx: -160, vy: -380, sink: 102, sway:  9, beat: 1.0, spin: -160, w: 5, h:  8, c: 4 },
    { x: -38, vx: -560, vy: -360, sink:  96, sway: 10, beat: 0.9, spin:  130, w: 4, h: 11, c: 0 },
    { x: -10, vx: -390, vy: -640, sink:  86, sway: 12, beat: 0.7, spin: -190, w: 6, h:  6, c: 3 },
    { x:  20, vx:  210, vy: -640, sink:  94, sway: 11, beat: 0.8, spin:  110, w: 4, h:  9, c: 2 },
    { x:  -2, vx: -290, vy: -300, sink: 120, sway:  6, beat: 1.4, spin: -260, w: 5, h:  7, c: 1 },
    { x:  12, vx:  -90, vy: -790, sink:  82, sway: 15, beat: 0.6, spin:   70, w: 5, h:  9, c: 0 },
    { x: -26, vx: -640, vy: -470, sink: 100, sway:  8, beat: 1.1, spin:  200, w: 4, h:  8, c: 4 },
    { x:  30, vx:   90, vy: -330, sink: 112, sway:  8, beat: 1.2, spin: -140, w: 6, h:  7, c: 3 }
]
const DRAG = 2.7

// Where a piece is, so long after the 7 landed. "flat" goes 1 to -1 and
// back: the paper turning over; below 0 it shows its back.
function paper(piece, since) {
    const slowed = (1 - Math.exp(-DRAG * since)) / DRAG
    const settle = Math.min(1, since / 0.8)
    const beat = 2 * Math.PI * piece.beat * since + piece.x
    return {
        x: piece.x + piece.vx * slowed + piece.sway * settle * Math.sin(beat),
        y: piece.sink * since + (piece.vy - piece.sink) * slowed,
        turn: piece.x * 7 + piece.spin * slowed + 24 * settle * Math.cos(beat),
        flat: Math.cos(beat * 1.6 + piece.vx),
        there: since <= 0 ? 0 : 1 - Math.max(0, Math.min(1, (since - PAPER_LASTS + 0.35) / 0.35))
    }
}
