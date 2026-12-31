/**
 * What a visitor is told while the file of a layer is on its way (issue #65).
 *
 * One watch lasts as long as a layer is on the map, or until "Try again". The trend layer reads
 * a new source at every step of its slider, and the message and the waiting time go on from one
 * to the next: with Play, they would otherwise start again every tenth of a second.
 *
 * OpenLayers reports a file that failed only in the state of its source: getView() then never
 * settles, and there is no 'error' event. A piece of the picture that failed is not asked for
 * again.
 *
 * Nor does it ask for more pieces at a time than its limit, of all sources together (16, and 1024 in
 * app.js, `maxTilesLoading`). If those of other sources took every place and never came, the year on
 * the map would ask for nothing. That is not the open sea, where nothing
 * is needed: `wanted` tells the two apart.
 *
 * `say` gets 'layer' (the file cannot be opened), 'part' (a piece of the picture is missing),
 * 'slow' (nothing at all has arrived for `patience` milliseconds) or null. app.js has the words.
 */
export function watchLayer(say, patience) {
  let now = null, opening = false, broken = false, problem, timer = null, ended = false;
  let lacking = () => false;     // whether the source on the map needs a piece that has not come
  let pieces = new Set();        // of the source on the map, on their way
  // The source before was left with pieces that had not come, and nothing has arrived since: the
  // time goes on. `bare`: the source on the map is open, and has not asked for a piece yet.
  let carried = false, bare = false;

  const tell = (what) => {
    if (ended || what === problem) return;
    problem = what;
    say(what);
  };
  const waiting = () => opening || pieces.size > 0;
  const wait = () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      timer = null;
      if (waiting() || lacking()) { if (!problem) tell('slow'); return; }
      // The new source needed nothing, as over the open sea.
      carried = false;
      if (problem === 'slow') tell(null);
    }, patience);
  };

  return {
    /**
     * Follow the source now on the map: resolves with its view when the file is open.
     * `complete` is called when no piece of it is missing or on its way. `wanted` gives the names
     * of the pieces that the map needs of it now, come or not.
     */
    follow(source, {ifItFails = 'layer', complete = () => {}, wanted = () => []} = {}) {
      carried = pieces.size > 0 || (carried && (bare || opening));
      if (!carried && !opening) wait();
      now = source; opening = true; broken = false; bare = false;
      const mine = pieces = new Set(), come = new Set();
      lacking = () => wanted().some((name) => !come.has(name));
      const failed = (what) => { broken = true; tell(what); };
      source.on('tileloadstart', ({tile}) => {
        if (source === now) {
          if (!waiting() && !carried) wait();
          bare = false;
        }
        mine.add(tile);
      });
      source.on('tileloadend', ({tile}) => {
        mine.delete(tile);
        come.add(tile.getKey?.());
        // Something arrived, of whatever source.
        carried = false;
        wait();
        if (problem === 'slow') tell(null);
        if (ended || source !== now || broken || waiting()) return;
        if (problem === 'part') tell(null);      // it was a piece of a source before
        complete();
      });
      source.on('tileloaderror', ({tile}) => { mine.delete(tile); if (source === now) failed('part'); });
      return new Promise((resolve, reject) => {
        source.on('change', () => { if (source.getState() === 'error') reject(source.getError()); });
        source.getView().then(resolve, reject);
      }).then((view) => {
        if (source === now) {
          opening = false; bare = true;
          // The start of a file can come from the browser's cache while the pieces hang.
          if (!carried || problem === 'slow') wait();
          if (problem !== 'part' && !(problem === 'slow' && carried)) tell(null);
        }
        return view;
      }, (error) => {
        if (source === now) { opening = false; failed(ifItFails); }
        throw error;
      });
    },
    /** The map has moved: it can need a piece that it cannot ask for. */
    look() { if (!ended && timer === null) wait(); },
    /** The layer is replaced, or tried again: nothing about it is said any more. */
    end() { ended = true; clearTimeout(timer); },
  };
}
