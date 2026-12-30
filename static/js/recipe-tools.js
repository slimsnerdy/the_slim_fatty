(function () {
    const CHECKS_STORAGE_KEY = 'tsf_recipe_checks';

    const UNICODE_FRACTIONS = {
        '¼': 1 / 4,
        '½': 1 / 2,
        '¾': 3 / 4,
        '⅐': 1 / 7,
        '⅑': 1 / 9,
        '⅒': 1 / 10,
        '⅓': 1 / 3,
        '⅔': 2 / 3,
        '⅕': 1 / 5,
        '⅖': 2 / 5,
        '⅗': 3 / 5,
        '⅘': 4 / 5,
        '⅙': 1 / 6,
        '⅚': 5 / 6,
        '⅛': 1 / 8,
        '⅜': 3 / 8,
        '⅝': 5 / 8,
        '⅞': 7 / 8,
    };

    const KITCHEN_FRACTIONS = [
        [0, ''],
        [1 / 8, '⅛'],
        [1 / 4, '¼'],
        [1 / 3, '⅓'],
        [3 / 8, '⅜'],
        [1 / 2, '½'],
        [5 / 8, '⅝'],
        [2 / 3, '⅔'],
        [3 / 4, '¾'],
        [7 / 8, '⅞'],
        [1, '1'],
    ];

    const UNICODE_CLASS = '¼½¾⅐⅑⅒⅓⅔⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞';
    const SINGLE_QTY_SRC =
        '(?:\\d+\\s*[' + UNICODE_CLASS + ']|\\d+\\s+\\d+\\/\\d+|\\d+\\/\\d+|[' + UNICODE_CLASS + ']|\\d+(?:\\.\\d+)?)';
    const LEADING_QTY_RE = new RegExp(
        '^(\\s*)(' + SINGLE_QTY_SRC + ')(?:(\\s*(?:[-–—]|to)\\s*)(' + SINGLE_QTY_SRC + '))?(?![\\d\\/x×°%])',
        'i'
    );

    const INGREDIENTS_HEADING_RE = /^ingredients\s*:?$/i;
    const STOP_SECTION_HEADING_RE = /^(instructions|directions|method|steps|preparation|notes|tips)\s*:?$/i;

    const UNIT_PAIRS = [
        ['cup', 'cups'],
        ['teaspoon', 'teaspoons'],
        ['tablespoon', 'tablespoons'],
        ['clove', 'cloves'],
        ['slice', 'slices'],
        ['can', 'cans'],
        ['pinch', 'pinches'],
        ['loaf', 'loaves'],
        ['bunch', 'bunches'],
        ['egg', 'eggs'],
        ['ounce', 'ounces'],
        ['pound', 'pounds'],
        ['gram', 'grams'],
        ['kilogram', 'kilograms'],
        ['rack', 'racks'],
        ['stick', 'sticks'],
        ['stalk', 'stalks'],
        ['sprig', 'sprigs'],
        ['sheet', 'sheets'],
        ['strip', 'strips'],
        ['head', 'heads'],
        ['piece', 'pieces'],
        ['disc', 'discs'],
        ['packet', 'packets'],
        ['package', 'packages'],
        ['jar', 'jars'],
        ['bottle', 'bottles'],
        ['dash', 'dashes'],
        ['drop', 'drops'],
    ];

    const UNIT_MAP = {};
    for (let i = 0; i < UNIT_PAIRS.length; i++) {
        const pair = UNIT_PAIRS[i];
        UNIT_MAP[pair[0]] = pair;
        UNIT_MAP[pair[1]] = pair;
    }

    function matchCase(source, target) {
        if (source === source.toUpperCase()) return target.toUpperCase();
        if (source[0] === source[0].toUpperCase()) {
            return target[0].toUpperCase() + target.slice(1);
        }
        return target;
    }

    function inflectLeadingUnit(rest, shouldBePlural) {
        if (!rest) return rest;
        return rest.replace(/^(\s+)([A-Za-z]+)\b/, function (full, ws, word) {
            const pair = UNIT_MAP[word.toLowerCase()];
            if (!pair) return full;
            const replacement = matchCase(word, shouldBePlural ? pair[1] : pair[0]);
            return ws + replacement;
        });
    }

    function normalizeText(str) {
        return (str || '').replace(/\u00a0/g, ' ').replace(/\s+/g, ' ').trim();
    }

    function readChecksStore() {
        try {
            const raw = localStorage.getItem(CHECKS_STORAGE_KEY);
            const parsed = raw ? JSON.parse(raw) : {};
            return parsed && typeof parsed === 'object' ? parsed : {};
        } catch (_err) {
            return {};
        }
    }

    function writeChecksStore(store) {
        try {
            localStorage.setItem(CHECKS_STORAGE_KEY, JSON.stringify(store));
        } catch (_err) {
            // Ignore storage quota / private-browsing failures
        }
    }

    function parseQuantity(token) {
        const cleaned = normalizeText(token);
        if (!cleaned) return null;

        // Mixed number with Unicode fraction: e.g. "1 ¾" or "1¾"
        const mixedUni = cleaned.match(new RegExp('^(\\d+)\\s*([' + UNICODE_CLASS + '])$'));
        if (mixedUni) {
            const fracVal = UNICODE_FRACTIONS[mixedUni[2]];
            if (typeof fracVal === 'number') {
                return parseInt(mixedUni[1], 10) + fracVal;
            }
        }

        // Mixed number with ASCII fraction: e.g. "1 1/2"
        const mixedAscii = cleaned.match(/^(\d+)\s+(\d+)\/(\d+)$/);
        if (mixedAscii) {
            const denom = parseInt(mixedAscii[3], 10);
            if (denom > 0) {
                return parseInt(mixedAscii[1], 10) + parseInt(mixedAscii[2], 10) / denom;
            }
        }

        // Standalone ASCII fraction: e.g. "1/2"
        const asciiFrac = cleaned.match(/^(\d+)\/(\d+)$/);
        if (asciiFrac) {
            const denom = parseInt(asciiFrac[2], 10);
            if (denom > 0) {
                return parseInt(asciiFrac[1], 10) / denom;
            }
        }

        // Standalone Unicode fraction: e.g. "½"
        if (cleaned.length === 1 && typeof UNICODE_FRACTIONS[cleaned] === 'number') {
            return UNICODE_FRACTIONS[cleaned];
        }

        // Integer or decimal
        const num = Number(cleaned);
        return Number.isFinite(num) && num > 0 ? num : null;
    }

    function formatQuantity(value) {
        if (!Number.isFinite(value) || value <= 0) {
            return '';
        }

        const whole = Math.floor(value);
        const rem = value - whole;

        let bestDiff = Infinity;
        let bestEntry = null;
        for (let i = 0; i < KITCHEN_FRACTIONS.length; i++) {
            const diff = Math.abs(rem - KITCHEN_FRACTIONS[i][0]);
            if (diff < bestDiff) {
                bestDiff = diff;
                bestEntry = KITCHEN_FRACTIONS[i];
            }
        }

        if (bestEntry && bestDiff <= 0.025) {
            const fracStr = bestEntry[1];
            if (fracStr === '1') {
                return String(whole + 1);
            }
            if (fracStr === '') {
                if (whole > 0) return String(whole);
            } else {
                return whole > 0 ? whole + ' ' + fracStr : fracStr;
            }
        }

        const rounded = Math.round(value * 100) / 100;
        return String(rounded);
    }

    function findFirstNonEmptyTextNode(root) {
        if (!root) return null;
        const children = root.childNodes;
        for (let i = 0; i < children.length; i++) {
            const node = children[i];
            if (node.nodeType === Node.TEXT_NODE) {
                if (node.nodeValue && /\S/.test(node.nodeValue.replace(/\u00a0/g, ' '))) {
                    return node;
                }
            } else if (node.nodeType === Node.ELEMENT_NODE) {
                const tag = node.tagName;
                if (tag === 'SCRIPT' || tag === 'STYLE') continue;
                const found = findFirstNonEmptyTextNode(node);
                if (found) return found;
            }
        }
        return null;
    }

    function copyTextToClipboard(text) {
        if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
            return navigator.clipboard.writeText(text).catch(function () {
                return fallbackCopy(text);
            });
        }
        return fallbackCopy(text);
    }

    function fallbackCopy(text) {
        return new Promise(function (resolve, reject) {
            try {
                const ta = document.createElement('textarea');
                ta.value = text;
                ta.setAttribute('readonly', '');
                ta.style.position = 'fixed';
                ta.style.opacity = '0';
                ta.style.pointerEvents = 'none';
                document.body.appendChild(ta);
                ta.select();
                const ok = document.execCommand('copy');
                document.body.removeChild(ta);
                if (ok) resolve();
                else reject(new Error('Copy command failed'));
            } catch (err) {
                reject(err);
            }
        });
    }

    function recipeToolsComponent(config) {
        const slug = String((config && config.slug) || '');

        return {
            slug: slug,
            scale: 1,
            copied: false,
            copyTimer: null,
            checkedCount: 0,
            hasIngredients: false,
            _scalableItems: [],
            _copyEntries: [],
            _checkableItems: [],

            init() {
                const article = this.$el.querySelector('article.recipe');
                if (!article) return;

                // 1. Locate INGREDIENTS heading inside article.recipe
                const headingCandidates = article.querySelectorAll('p, h2, h3, h4, h5, h6');
                let ingredientsHeading = null;
                for (let i = 0; i < headingCandidates.length; i++) {
                    const el = headingCandidates[i];
                    if (el.closest('ul, ol')) continue;
                    if (INGREDIENTS_HEADING_RE.test(normalizeText(el.textContent))) {
                        ingredientsHeading = el;
                        break;
                    }
                }

                // 2. Collect ingredient <ul> items between INGREDIENTS and INSTRUCTIONS/<ol>
                const ingredientLis = [];
                let cursor = ingredientsHeading ? ingredientsHeading.nextElementSibling : article.firstElementChild;
                while (cursor) {
                    if (cursor.tagName === 'OL') {
                        break;
                    }
                    if (/^(P|H[2-6])$/.test(cursor.tagName)) {
                        const text = normalizeText(cursor.textContent);
                        if (STOP_SECTION_HEADING_RE.test(text)) {
                            break;
                        }
                        if (text) {
                            this._copyEntries.push({ type: 'subheading', text: text });
                        }
                    } else if (cursor.tagName === 'UL') {
                        const lis = cursor.querySelectorAll(':scope > li');
                        for (let j = 0; j < lis.length; j++) {
                            ingredientLis.push(lis[j]);
                            this._copyEntries.push({ type: 'item', el: lis[j] });
                        }
                    }
                    cursor = cursor.nextElementSibling;
                }

                this.hasIngredients = ingredientLis.length > 0;

                // Mount toolbar flush-right on the same horizontal row as the INGREDIENTS heading (only when ingredients exist)
                const toolbar = this.$refs.toolbar;
                if (this.hasIngredients && toolbar) {
                    if (ingredientsHeading) {
                        const headerRow = document.createElement('div');
                        headerRow.className =
                            'recipe-ingredients-header flex flex-wrap items-center justify-between gap-3 pb-3 mb-4 border-b border-stone-200 dark:border-stone-800';
                        ingredientsHeading.parentNode.insertBefore(headerRow, ingredientsHeading);
                        headerRow.appendChild(ingredientsHeading);
                        headerRow.appendChild(toolbar);
                    } else {
                        const fallbackRow = document.createElement('div');
                        fallbackRow.className =
                            'recipe-ingredients-header flex flex-wrap items-center justify-end gap-3 pb-3 mb-4 border-b border-stone-200 dark:border-stone-800 print:hidden';
                        article.insertBefore(fallbackRow, article.firstChild);
                        fallbackRow.appendChild(toolbar);
                    }
                }

                // 3. Parse scalable leading quantities (traversing into inline tags like <strong>/<em>/<span>)
                for (let i = 0; i < ingredientLis.length; i++) {
                    const li = ingredientLis[i];
                    const textNode = findFirstNonEmptyTextNode(li);
                    if (!textNode) continue;

                    const raw = textNode.nodeValue;
                    const normalizedForMatch = raw.replace(/\u00a0/g, ' ');
                    const match = normalizedForMatch.match(LEADING_QTY_RE);
                    if (!match) continue;

                    const qty1 = parseQuantity(match[2]);
                    if (qty1 === null) continue;

                    const hasRange = Boolean(match[3] && match[4]);
                    const qty2 = hasRange ? parseQuantity(match[4]) : null;
                    if (hasRange && qty2 === null) continue;

                    this._scalableItems.push({
                        textNode: textNode,
                        originalText: raw,
                        leadingWs: match[1] || '',
                        qty1: qty1,
                        sep: hasRange ? match[3] : '',
                        qty2: qty2,
                        rest: raw.slice(match[0].length),
                    });
                }

                // 4. Make ingredient items & instruction steps checkable (persisted per slug)
                const stepLis = Array.prototype.slice.call(article.querySelectorAll('ol > li'));
                const savedChecks = this._readSlugChecks();

                this._bindCheckables(ingredientLis, 'ing', savedChecks.ing);
                this._bindCheckables(stepLis, 'step', savedChecks.step);
                this._recountChecked();
            },

            _readSlugChecks() {
                if (!this.slug) return { ing: [], step: [] };
                const store = readChecksStore();
                const entry = store[this.slug];
                if (!entry || typeof entry !== 'object') {
                    return { ing: [], step: [] };
                }
                return {
                    ing: Array.isArray(entry.ing) ? entry.ing : [],
                    step: Array.isArray(entry.step) ? entry.step : [],
                };
            },

            _persistChecks() {
                if (!this.slug) return;
                const store = readChecksStore();
                const ing = [];
                const step = [];
                for (let i = 0; i < this._checkableItems.length; i++) {
                    const rec = this._checkableItems[i];
                    if (rec.checked) {
                        if (rec.kind === 'ing') ing.push(rec.index);
                        else step.push(rec.index);
                    }
                }
                if (ing.length === 0 && step.length === 0) {
                    delete store[this.slug];
                } else {
                    store[this.slug] = { ing: ing, step: step };
                }
                writeChecksStore(store);
            },

            _bindCheckables(elements, kind, initialCheckedIndices) {
                const self = this;
                const checkedSet = new Set(initialCheckedIndices || []);

                for (let i = 0; i < elements.length; i++) {
                    const li = elements[i];
                    const isInitiallyChecked = checkedSet.has(i);
                    let targetEl = li;

                    if (kind === 'ing') {
                        li.classList.add('tsf-ingredient-item');

                        const hitEl = document.createElement('div');
                        hitEl.className =
                            'tsf-checkable-item tsf-ingredient-hit inline-flex w-fit max-w-full items-start gap-3 cursor-pointer';

                        const boxEl = document.createElement('span');
                        boxEl.className =
                            'tsf-ingredient-box inline-flex items-center justify-center w-3.5 h-3.5 mt-1 shrink-0 rounded-none border border-stone-400 dark:border-stone-500 transition-colors';
                        boxEl.setAttribute('aria-hidden', 'true');
                        boxEl.innerHTML =
                            '<svg class="tsf-ingredient-check w-2.5 h-2.5 opacity-0 transition-opacity" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M2.25 6.25L4.75 8.75L9.75 3.5"/></svg>';

                        const labelEl = document.createElement('span');
                        labelEl.className = 'tsf-ingredient-label min-w-0';
                        while (li.firstChild) {
                            labelEl.appendChild(li.firstChild);
                        }

                        hitEl.appendChild(boxEl);
                        hitEl.appendChild(labelEl);
                        li.appendChild(hitEl);
                        targetEl = hitEl;
                    } else {
                        li.classList.add('tsf-step-item');

                        const ol = li.parentElement;
                        const siblingLis = ol
                            ? Array.prototype.filter.call(ol.children, function (el) {
                                  return el.tagName === 'LI';
                              })
                            : [];
                        const stepIdx = siblingLis.indexOf(li);
                        const stepNumber = stepIdx !== -1 ? stepIdx + 1 : i + 1;

                        const hitEl = document.createElement('div');
                        hitEl.className =
                            'tsf-checkable-item tsf-step-hit inline-flex w-fit max-w-full items-start gap-6';

                        const badgeEl = document.createElement('span');
                        badgeEl.className =
                            'tsf-step-badge inline-flex items-center justify-center w-8 h-8 shrink-0 rounded-none bg-stone-900 dark:bg-stone-100 text-white dark:text-stone-900 text-sm';
                        badgeEl.setAttribute('aria-hidden', 'true');
                        badgeEl.textContent = String(stepNumber);

                        const labelEl = document.createElement('span');
                        labelEl.className = 'tsf-step-label min-w-0';
                        while (li.firstChild) {
                            labelEl.appendChild(li.firstChild);
                        }

                        hitEl.appendChild(badgeEl);
                        hitEl.appendChild(labelEl);
                        li.appendChild(hitEl);
                        targetEl = hitEl;
                    }

                    const record = {
                        el: targetEl,
                        kind: kind,
                        index: i,
                        checked: isInitiallyChecked,
                    };
                    this._checkableItems.push(record);

                    targetEl.setAttribute('role', 'checkbox');
                    targetEl.setAttribute('tabindex', '0');
                    targetEl.setAttribute('aria-checked', isInitiallyChecked ? 'true' : 'false');
                    if (isInitiallyChecked) {
                        targetEl.classList.add('is-checked');
                    }

                    const toggle = function () {
                        record.checked = !record.checked;
                        targetEl.classList.toggle('is-checked', record.checked);
                        targetEl.setAttribute('aria-checked', record.checked ? 'true' : 'false');
                        self._recountChecked();
                        self._persistChecks();
                    };

                    targetEl.addEventListener('click', function (event) {
                        if (event.target && event.target.closest('a, button')) {
                            return;
                        }
                        if (kind === 'step' && event.detail > 0 && !self._isPointInStepHit(targetEl, event)) {
                            return;
                        }
                        toggle();
                    });

                    targetEl.addEventListener('keydown', function (event) {
                        if (event.target && event.target.closest('a, button')) {
                            return;
                        }
                        if (event.key === ' ' || event.key === 'Enter') {
                            event.preventDefault();
                            toggle();
                        }
                    });

                    if (kind === 'step') {
                        targetEl.addEventListener('pointermove', function (event) {
                            if (event.pointerType === 'touch') return;
                            const isHit = self._isPointInStepHit(targetEl, event);
                            targetEl.classList.toggle('is-pointer-hit', isHit);
                        });
                        targetEl.addEventListener('pointerleave', function () {
                            targetEl.classList.remove('is-pointer-hit');
                        });
                    }
                }
            },

            _isPointInStepHit(hitEl, event) {
                if (event.target && event.target.closest('.tsf-step-badge')) {
                    return true;
                }

                const labelEl = hitEl.querySelector('.tsf-step-label');
                if (!labelEl) return false;

                if (event.target && event.target.closest('img, svg') && labelEl.contains(event.target)) {
                    return true;
                }

                const x = event.clientX;
                const y = event.clientY;
                let caretNode = null;
                let caretOffset = -1;

                if (typeof document.caretPositionFromPoint === 'function') {
                    const pos = document.caretPositionFromPoint(x, y);
                    if (pos) {
                        caretNode = pos.offsetNode;
                        caretOffset = pos.offset;
                    }
                } else if (typeof document.caretRangeFromPoint === 'function') {
                    const caretRange = document.caretRangeFromPoint(x, y);
                    if (caretRange) {
                        caretNode = caretRange.startContainer;
                        caretOffset = caretRange.startOffset;
                    }
                } else {
                    return true;
                }

                if (!caretNode || caretNode.nodeType !== Node.TEXT_NODE || !labelEl.contains(caretNode)) {
                    return false;
                }

                const text = caretNode.nodeValue || '';
                const start = text.search(/\S/);
                if (start === -1) return false;
                let end = text.length;
                while (end > start && /\s/.test(text.charAt(end - 1))) {
                    end--;
                }

                const charRange = document.createRange();
                const candidates = [caretOffset, caretOffset - 1];
                for (let c = 0; c < candidates.length; c++) {
                    const idx = candidates[c];
                    if (idx < start || idx >= end) continue;
                    charRange.setStart(caretNode, idx);
                    charRange.setEnd(caretNode, idx + 1);
                    const rects = charRange.getClientRects();
                    for (let r = 0; r < rects.length; r++) {
                        const rect = rects[r];
                        if (rect.width <= 0 || rect.height <= 0) continue;
                        if (x >= rect.left - 1 && x <= rect.right + 1 && y >= rect.top && y <= rect.bottom) {
                            return true;
                        }
                    }
                }

                return false;
            },

            _recountChecked() {
                let count = 0;
                for (let i = 0; i < this._checkableItems.length; i++) {
                    if (this._checkableItems[i].checked) count++;
                }
                this.checkedCount = count;
            },

            setScale(nextScale) {
                this.scale = nextScale;
                for (let i = 0; i < this._scalableItems.length; i++) {
                    const item = this._scalableItems[i];
                    if (nextScale === 1) {
                        item.textNode.nodeValue = item.originalText;
                    } else {
                        const scaled1 = item.qty1 * nextScale;
                        const formatted1 = formatQuantity(scaled1);
                        if (item.qty2 !== null) {
                            const scaled2 = item.qty2 * nextScale;
                            const formatted2 = formatQuantity(scaled2);
                            const rest = inflectLeadingUnit(item.rest, scaled2 > 1 + 1e-9);
                            item.textNode.nodeValue = item.leadingWs + formatted1 + item.sep + formatted2 + rest;
                        } else {
                            const rest = inflectLeadingUnit(item.rest, scaled1 > 1 + 1e-9);
                            item.textNode.nodeValue = item.leadingWs + formatted1 + rest;
                        }
                    }
                }
            },

            resetChecks() {
                for (let i = 0; i < this._checkableItems.length; i++) {
                    const rec = this._checkableItems[i];
                    rec.checked = false;
                    rec.el.classList.remove('is-checked');
                    rec.el.setAttribute('aria-checked', 'false');
                }
                this.checkedCount = 0;
                this._persistChecks();
            },

            copyIngredients() {
                const lines = [];
                for (let i = 0; i < this._copyEntries.length; i++) {
                    const entry = this._copyEntries[i];
                    if (entry.type === 'subheading') {
                        if (lines.length > 0) lines.push('');
                        lines.push(entry.text + ':');
                    } else if (entry.type === 'item' && entry.el) {
                        const line = normalizeText(entry.el.textContent);
                        if (line) {
                            lines.push('- ' + line);
                        }
                    }
                }

                const text = lines.join('\n').trim();
                if (!text) return;

                const self = this;
                copyTextToClipboard(text).then(function () {
                    self.copied = true;
                    if (self.copyTimer) clearTimeout(self.copyTimer);
                    self.copyTimer = setTimeout(function () {
                        self.copied = false;
                    }, 2000);
                });
            },
        };
    }

    let registered = false;

    function registerRecipeTools() {
        if (registered || !window.Alpine || typeof window.Alpine.data !== 'function') {
            return;
        }
        registered = true;
        window.Alpine.data('recipeTools', recipeToolsComponent);
    }

    document.addEventListener('alpine:init', registerRecipeTools);
    if (window.Alpine) {
        registerRecipeTools();
    }
})();
