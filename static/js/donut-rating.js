(function () {
    const STORAGE_KEY = 'tsf_donut_ratings';

    function readStore() {
        try {
            const raw = localStorage.getItem(STORAGE_KEY);
            const parsed = raw ? JSON.parse(raw) : {};
            return parsed && typeof parsed === 'object' ? parsed : {};
        } catch (_err) {
            return {};
        }
    }

    function writeStore(store) {
        try {
            localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
        } catch (_err) {
            // Ignore storage quota / private-browsing failures
        }
    }

    function getCookie(name) {
        const cookies = document.cookie ? document.cookie.split(';') : [];
        for (let i = 0; i < cookies.length; i++) {
            const part = cookies[i].trim();
            if (part.indexOf(name + '=') === 0) {
                return decodeURIComponent(part.slice(name.length + 1));
            }
        }
        return '';
    }

    function donutRatingComponent(config) {
        const initialStore = readStore();
        const savedVal = Number(initialStore[config.slug]);
        const initialUserRating = Number.isInteger(savedVal) && savedVal >= 1 && savedVal <= 5 ? savedVal : 0;

        return {
            slug: config.slug,
            rateUrl: config.rateUrl,
            csrfToken: config.csrfToken || '',
            average: Number(config.average) || 0,
            count: Number(config.count) || 0,
            userRating: initialUserRating,
            hoverRating: 0,
            open: false,
            shiftX: 0,
            closeTimer: null,
            submitting: false,
            feedback: initialUserRating ? 'Your rating: ' + initialUserRating + ' / 5 (click a donut to update)' : '',

            get formattedAverage() {
                return Number(this.average).toFixed(1);
            },

            get summaryLabel() {
                if (this.count > 0) {
                    return this.formattedAverage + ' (' + this.count + ')';
                }
                return 'Rate this recipe';
            },

            get detailLabel() {
                if (this.count > 0) {
                    return this.formattedAverage + ' / 5 from ' + this.count + ' rating' + (this.count === 1 ? '' : 's');
                }
                return 'Be the first to rate this recipe';
            },

            get popoverStatus() {
                if (this.userRating > 0) {
                    return 'Your rating: ' + this.userRating + ' / 5';
                }
                return 'Rate this recipe';
            },

            positionPopover() {
                this.shiftX = 0;
                this.$nextTick(() => {
                    const el = this.$refs.popover;
                    if (!el) return;
                    const pad = 12;
                    const rect = el.getBoundingClientRect();
                    const maxLeft = Math.max(pad, window.innerWidth - rect.width - pad);
                    const targetLeft = Math.min(Math.max(rect.left, pad), maxLeft);
                    this.shiftX = Math.round(targetLeft - rect.left);
                });
            },

            togglePopover() {
                this.open = !this.open;
                this.hoverRating = 0;
                if (this.open) {
                    this.positionPopover();
                }
            },

            isDonutActive(n) {
                const activeLevel = this.hoverRating > 0 ? this.hoverRating : this.userRating;
                return n <= activeLevel;
            },

            async submitRating(rating) {
                if (this.submitting) {
                    return;
                }
                if (this.closeTimer) {
                    clearTimeout(this.closeTimer);
                    this.closeTimer = null;
                }
                const prevRating = this.userRating > 0 ? this.userRating : null;
                if (prevRating === rating) {
                    this.feedback = 'Your rating: ' + rating + ' / 5';
                    if (this.open) {
                        this.closeTimer = setTimeout(() => {
                            this.open = false;
                            this.hoverRating = 0;
                        }, 400);
                    }
                    return;
                }

                const prevAverage = this.average;
                const prevCount = this.count;

                // Optimistic UI update
                const estimatedSum = prevAverage * prevCount;
                const nextCount = prevRating === null ? prevCount + 1 : Math.max(prevCount, 1);
                const nextSum = prevRating === null
                    ? estimatedSum + rating
                    : Math.max(0, estimatedSum + (rating - prevRating));
                this.userRating = rating;
                this.count = nextCount;
                this.average = nextCount > 0 ? Math.round((nextSum / nextCount) * 10) / 10 : 0;
                this.feedback = 'Saving your ' + rating + ' / 5 rating...';
                this.submitting = true;

                try {
                    const token = getCookie('csrftoken') || this.csrfToken;
                    const resp = await fetch(this.rateUrl, {
                        method: 'POST',
                        credentials: 'same-origin',
                        headers: {
                            'Content-Type': 'application/json',
                            'X-CSRFToken': token,
                        },
                        body: JSON.stringify({
                            rating: rating,
                        }),
                    });

                    if (!resp.ok) {
                        const err = new Error('Request failed with status ' + resp.status);
                        err.status = resp.status;
                        throw err;
                    }

                    const data = await resp.json();
                    this.average = Number(data.average) || 0;
                    this.count = Number(data.count) || 0;

                    const store = readStore();
                    store[this.slug] = rating;
                    writeStore(store);

                    this.feedback = prevRating === null
                        ? 'Thanks! You rated this ' + rating + ' / 5'
                        : 'Updated your rating to ' + rating + ' / 5';

                    if (this.open) {
                        this.closeTimer = setTimeout(() => {
                            this.open = false;
                            this.hoverRating = 0;
                        }, 400);
                    }
                } catch (err) {
                    this.userRating = prevRating || 0;
                    this.average = prevAverage;
                    this.count = prevCount;
                    this.feedback = err && err.status === 429
                        ? 'Too many requests. Please wait a moment.'
                        : 'Could not save rating. Please try again.';
                } finally {
                    this.submitting = false;
                }
            },
        };
    }

    function registerComponent() {
        if (window.Alpine && typeof window.Alpine.data === 'function') {
            window.Alpine.data('donutRating', donutRatingComponent);
        }
    }

    document.addEventListener('alpine:init', registerComponent);
    if (window.Alpine) {
        registerComponent();
    }
})();
