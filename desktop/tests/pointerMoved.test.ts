import { strict as assert } from 'node:assert';
import test from 'node:test';
import { pointerWatch } from '../src/ui/pointerMoved';

test('a list drawn under a resting pointer is not the pointer moving; a pointer moved is', () => {
  const watch = pointerWatch();
  assert.equal(watch.moved({ screenX: 400, screenY: 300 }), false, 'the first only says where it is');
  assert.equal(watch.moved({ screenX: 400, screenY: 300 }), false, 'the list drawn again under it');
  assert.equal(watch.moved({ screenX: 400, screenY: 301 }), true);
  assert.equal(watch.moved({ screenX: 400, screenY: 301 }), false);
  watch.forget();
  assert.equal(watch.moved({ screenX: 10, screenY: 10 }), false, 'opened again, wherever it was before');
});
