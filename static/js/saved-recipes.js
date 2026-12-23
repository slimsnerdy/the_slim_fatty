(function () {
    const STORAGE_KEY = 'tsf_saved_recipes';

    function readSavedRecipes() {
        try {
            const raw = localStorage.getItem(STORAGE_KEY);
            const parsed = raw ? JSON.parse(raw) : [];
            if (!Array.isArray(parsed)) return [];
            return parsed.filter(function (item) {
                return item && typeof item === 'object' && typeof item.slug === 'string' && item.slug.trim() !== '';
            });
        } catch (_err) {
            return [];
        }
    }

    function writeSavedRecipes(items) {
        try {
            localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
        } catch (_err) {
            // Ignore storage quota / private-browsing failures
        }
    }

    let registered = false;

    function registerSavedRecipesStore() {
        if (registered || !window.Alpine || typeof window.Alpine.store !== 'function') {
            return;
        }
        registered = true;

        window.Alpine.store('savedRecipes', {
            items: readSavedRecipes(),
            drawerOpen: false,

            get count() {
                return this.items.length;
            },

            isSaved(slug) {
                return this.items.some(function (item) {
                    return item.slug === slug;
                });
            },

            toggle(recipe) {
                if (!recipe || !recipe.slug) return;
                if (this.isSaved(recipe.slug)) {
                    this.remove(recipe.slug);
                } else {
                    const entry = {
                        slug: String(recipe.slug),
                        title: String(recipe.title || ''),
                        url: String(recipe.url || ''),
                        image: String(recipe.image || ''),
                    };
                    this.items = [entry].concat(this.items);
                    writeSavedRecipes(this.items);
                }
            },

            remove(slug) {
                this.items = this.items.filter(function (item) {
                    return item.slug !== slug;
                });
                writeSavedRecipes(this.items);
            },

            clear() {
                this.items = [];
                writeSavedRecipes(this.items);
            },

            openDrawer() {
                this.drawerOpen = true;
                document.body.classList.add('overflow-hidden');
            },

            closeDrawer() {
                this.drawerOpen = false;
                document.body.classList.remove('overflow-hidden');
            },

            syncFromStorage() {
                this.items = readSavedRecipes();
            },
        });

        window.addEventListener('storage', function (event) {
            if (event.key === STORAGE_KEY && window.Alpine && window.Alpine.store('savedRecipes')) {
                window.Alpine.store('savedRecipes').syncFromStorage();
            }
        });
    }

    document.addEventListener('alpine:init', registerSavedRecipesStore);
    if (window.Alpine) {
        registerSavedRecipesStore();
    }
})();
