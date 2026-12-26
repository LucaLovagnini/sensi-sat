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
 * `say` gets 'layer' (the file cannot be opened), 'part' (a piece of the picture is missing),
 * 'slow' (nothing at all has arrived for `patience` milliseconds) or null. app.js has the words.
 */
export function watchLayer(say, patience) {
  let now = null, opening = false, broken = false, problem, timer, ended = false;
  const pieces = new Set();        // on their way, of every source: a new one waits for them too

  const tell = (what) => {
    if (ended || what === problem) return;
    problem = what;
    say(what);
  };
  const waiting = () => opening || pieces.size > 0;
  const wait = () => {
    clearTimeout(timer);
    timer = setTimeout(() => { if (waiting() && !problem) tell('slow'); }, patience);
  };
  const pieceArrived = () => {
    wait();
    // One good piece does not mend the picture. All of them, of a newer source, do.
    if (problem === 'slow' || (problem === 'part' && !broken && !waiting())) tell(null);
  };

  return {
    /**
     * Follow the source now on the map: resolves with its view when the file is open.
     * `complete` is called when no piece of it is missing or on its way.
     */
    follow(source, {ifItFails = 'layer', complete = () => {}} = {}) {
      if (!waiting()) wait();
      now = source; opening = true; broken = false;
      const failed = (what) => { broken = true; tell(what); };
      source.on('tileloadstart', ({tile}) => { if (!waiting()) wait(); pieces.add(tile); });
      source.on('tileloadend', ({tile}) => { 
        pieces.delete(tile);
        pieceArrived();
        if (!ended && source === now && !broken && !waiting()) complete();
      });
      source.on('tileloaderror', ({tile}) => { pieces.delete(tile); if (source === now) failed('part'); });
      return new Promise((resolve, reject) => {
        source.on('change', () => { if (source.getState() === 'error') reject(source.getError()); });
        source.getView().then(resolve, reject);
      }).then((view) => {
        if (source === now) {
          opening = false;
          // The start of a file can come from the browser's cache while the pieces hang.
          if (!pieces.size) wait();
          if (problem !== 'part' && !(problem === 'slow' && pieces.size)) tell(null);
        }
        return view;
      }, (error) => {
        if (source === now) { opening = false; failed(ifItFails); }
        throw error;
      });
    },
    /** The layer is replaced, or tried again: nothing about it is said any more. */
    end() { ended = true; clearTimeout(timer); },
  };
}
