(function () {
    function initSearchAutocomplete() {
        // 🔍 JOE 🆒'S 🐤-STYLE Instant Visual Search Drawer Controller
        const searchDrawer = document.getElementById('search-drawer');
        const searchBackdrop = document.getElementById('search-drawer-backdrop');
        const searchPanel = document.getElementById('search-drawer-panel');
        const drawerInput = document.getElementById('drawer-search-input');
        const drawerClear = document.getElementById('drawer-search-clear');
        const drawerClose = document.getElementById('drawer-search-close');
        const pillsList = document.getElementById('drawer-pills-list');
        const resultsTitle = document.getElementById('drawer-results-title');
        const resultsGrid = document.getElementById('drawer-results-grid');
        const emptyState = document.getElementById('drawer-empty-state');
        const viewAllLink = document.getElementById('drawer-view-all');

        if (!searchDrawer) return;

        const autocompleteUrl = searchDrawer.dataset.autocompleteUrl || '/search/autocomplete/';
        const searchUrl = searchDrawer.dataset.searchUrl || '/search/';

        let popularCache = null;
        let searchDebounceTimer = null;

        const escapeHtml = (str) => {
            if (!str) return '';
            const div = document.createElement('div');
            div.textContent = str;
            return div.innerHTML;
        };

        const highlightMatch = (text, query) => {
            if (!query) return escapeHtml(text);
            const escapedText = escapeHtml(text);
            const escapedQuery = query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
            const regex = new RegExp(`(${escapedQuery})`, 'gi');
            return escapedText.replace(regex, '<span class="underline underline-offset-2 decoration-stone-400 font-normal">$1</span>');
        };

        const renderResults = (items, query, isPopular, totalCount = 0) => {
            if (!resultsGrid || !emptyState || !resultsTitle || !viewAllLink) return;
            resultsGrid.innerHTML = '';
            if (!items || items.length === 0) {
                resultsGrid.classList.add('hidden');
                emptyState.textContent = 'No recipes found matching your query. Try searching for popular tags above.';
                emptyState.classList.remove('hidden');
                viewAllLink.classList.add('hidden');
                resultsTitle.textContent = `0 results for "${query}"`;
                return;
            }

            resultsGrid.classList.remove('hidden');
            emptyState.textContent = '';
            emptyState.classList.add('hidden');

            if (isPopular) {
                resultsTitle.textContent = 'Popular Recipes';
                viewAllLink.classList.add('hidden');
            } else {
                resultsTitle.textContent = `Results for "${query}"`;
                if (totalCount > 12) {
                    viewAllLink.href = `${searchUrl}?q=${encodeURIComponent(query)}`;
                    viewAllLink.textContent = `VIEW ALL ${totalCount} RESULTS`;
                    viewAllLink.classList.remove('hidden');
                } else {
                    viewAllLink.classList.add('hidden');
                }
            }

            items.forEach(item => {
                const card = document.createElement('a');
                card.href = item.url;
                card.className = 'search-result-card hig-card group flex flex-col bg-white dark:bg-stone-900 rounded-none border border-stone-200 dark:border-stone-800 hover:border-stone-400 dark:hover:border-stone-600 overflow-hidden';
                card.innerHTML = `
                    <div class="aspect-square w-full overflow-hidden bg-stone-100 dark:bg-stone-800 relative">
                        <img src="${item.image_url}" alt="${escapeHtml(item.title)}" data-pin-nopin="true" data-pin-no-hover="true" class="w-full h-full object-cover group-hover:scale-105 transition-transform duration-500 ease-hig-decel">
                    </div>
                    <div class="p-2.5 flex flex-col flex-grow">
                        ${item.category_label ? `<span class="text-[10px] font-sans font-semibold uppercase tracking-widest text-stone-900 dark:text-stone-100 mb-1.5 border-b border-stone-300 dark:border-stone-700 pb-0.5 inline-block self-start line-clamp-1">${escapeHtml(item.category_label)}</span>` : ''}
                        <p class="search-card-title text-xs sm:text-sm font-cardo font-normal text-stone-900 dark:text-stone-100 group-hover:text-stone-500 dark:group-hover:text-stone-400 transition-colors leading-snug line-clamp-2">
                            ${highlightMatch(item.title, query)}
                        </p>
                    </div>
                `;
                resultsGrid.appendChild(card);
            });
        };

        const renderPills = (tags) => {
            if (!pillsList) return;
            pillsList.innerHTML = '';
            tags.forEach(tag => {
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'drawer-pill hig-press cursor-pointer px-3 py-1 text-xs font-sans tracking-wide rounded-none border border-stone-900/15 dark:border-white/15 bg-stone-900/[0.06] dark:bg-white/10 text-stone-800 dark:text-stone-200 hover:bg-stone-900/[0.12] dark:hover:bg-white/20 hover:border-stone-900/25 dark:hover:border-white/30 hover:text-stone-950 dark:hover:text-white';
                btn.textContent = `#${tag}`;
                btn.setAttribute('data-tag', tag);
                btn.addEventListener('click', () => {
                    if (drawerInput) {
                        drawerInput.value = tag;
                        if (drawerClear) drawerClear.classList.remove('hidden');
                        fetchSearch(tag);
                    }
                });
                pillsList.appendChild(btn);
            });
        };

        const fetchPopular = async () => {
            if (popularCache) {
                renderResults(popularCache.results, '', true);
                if (popularCache.suggested_tags) renderPills(popularCache.suggested_tags);
                return;
            }
            try {
                const res = await fetch(`${autocompleteUrl}?q=`);
                if (!res.ok) return;
                const data = await res.json();
                popularCache = data;
                renderResults(data.results, '', true);
                if (data.suggested_tags) renderPills(data.suggested_tags);
            } catch (err) {
                console.error('Error fetching popular recipes:', err);
            }
        };

        const fetchSearch = async (query) => {
            if (!query) {
                fetchPopular();
                return;
            }
            try {
                const res = await fetch(`${autocompleteUrl}?q=${encodeURIComponent(query)}`);
                if (!res.ok) return;
                const data = await res.json();
                renderResults(data.results, query, false, data.total_count ?? data.results.length);
            } catch (err) {
                console.error('Error fetching search results:', err);
            }
        };

        const openSearchDrawer = () => {
            if (!searchDrawer || !searchBackdrop || !searchPanel) return;
            searchDrawer.classList.remove('pointer-events-none', 'opacity-0', 'invisible');
            searchDrawer.setAttribute('aria-hidden', 'false');
            document.body.classList.add('overflow-hidden');

            requestAnimationFrame(() => {
                searchBackdrop.classList.remove('opacity-0');
                searchBackdrop.classList.add('opacity-100');
                searchPanel.classList.remove('-translate-y-full');
                searchPanel.classList.add('translate-y-0');
            });

            if (drawerInput) {
                setTimeout(() => drawerInput.focus(), 100);
                if (!drawerInput.value.trim()) {
                    fetchPopular();
                } else {
                    fetchSearch(drawerInput.value.trim());
                }
            }
        };

        const closeSearchDrawer = () => {
            if (!searchDrawer || !searchBackdrop || !searchPanel) return;
            searchBackdrop.classList.remove('opacity-100');
            searchBackdrop.classList.add('opacity-0');
            searchPanel.classList.remove('translate-y-0');
            searchPanel.classList.add('-translate-y-full');

            setTimeout(() => {
                searchDrawer.classList.add('pointer-events-none', 'opacity-0', 'invisible');
                searchDrawer.setAttribute('aria-hidden', 'true');
                document.body.classList.remove('overflow-hidden');
            }, 220);
        };

        // Open triggers
        const searchOpenBtn = document.getElementById('search-drawer-open');
        if (searchOpenBtn) searchOpenBtn.addEventListener('click', openSearchDrawer);

        const navSearchInput = document.querySelector('#nav-search-form input[name="q"]');
        if (navSearchInput) {
            navSearchInput.addEventListener('focus', (e) => {
                e.preventDefault();
                navSearchInput.blur();
                openSearchDrawer();
            });
            navSearchInput.addEventListener('click', (e) => {
                e.preventDefault();
                openSearchDrawer();
            });
        }

        const mobileSearchInput = document.querySelector('#mobile-search-form input[name="q"]');
        if (mobileSearchInput) {
            mobileSearchInput.addEventListener('focus', (e) => {
                e.preventDefault();
                mobileSearchInput.blur();
                const mobileCloseBtn = document.getElementById('mobile-drawer-close');
                if (mobileCloseBtn) mobileCloseBtn.click();
                openSearchDrawer();
            });
        }

        if (drawerClose) drawerClose.addEventListener('click', closeSearchDrawer);
        if (searchBackdrop) searchBackdrop.addEventListener('click', closeSearchDrawer);

        if (drawerClear && drawerInput) {
            drawerClear.addEventListener('click', () => {
                drawerInput.value = '';
                drawerClear.classList.add('hidden');
                drawerInput.focus();
                fetchPopular();
            });
        }

        if (drawerInput) {
            drawerInput.addEventListener('input', (e) => {
                const val = e.target.value.trim();
                if (drawerClear) {
                    if (val.length > 0) {
                        drawerClear.classList.remove('hidden');
                    } else {
                        drawerClear.classList.add('hidden');
                    }
                }
                clearTimeout(searchDebounceTimer);
                searchDebounceTimer = setTimeout(() => {
                    fetchSearch(val);
                }, 250);
            });
        }

        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && searchDrawer && searchDrawer.getAttribute('aria-hidden') === 'false') {
                closeSearchDrawer();
            }
            if ((e.key === '/' || ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k')) &&
                !['INPUT', 'TEXTAREA'].includes(document.activeElement?.tagName)) {
                e.preventDefault();
                openSearchDrawer();
            }
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initSearchAutocomplete);
    } else {
        initSearchAutocomplete();
    }
})();
