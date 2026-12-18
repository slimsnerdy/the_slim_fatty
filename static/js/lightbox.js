(function () {
    let currentImgIndex = 0;
    let loadToken = 0;

    function getLightboxImages() {
        const box = document.getElementById('customLightbox');
        if (!box || !box.dataset.lightboxImages) {
            return [];
        }
        try {
            const parsed = JSON.parse(box.dataset.lightboxImages);
            return Array.isArray(parsed) ? parsed : [];
        } catch (_err) {
            return [];
        }
    }

    const lightboxImages = getLightboxImages();

    function ensureLightboxOnBody() {
        const box = document.getElementById('customLightbox');
        if (box && box.parentNode !== document.body) {
            document.body.appendChild(box);
        }
        return box;
    }

    function preloadAdjacent(index) {
        if (lightboxImages.length <= 1) return;
        const nextIdx = (index + 1) % lightboxImages.length;
        const prevIdx = (index - 1 + lightboxImages.length) % lightboxImages.length;
        [nextIdx, prevIdx].forEach(function (idx) {
            const src = lightboxImages[idx];
            if (!src) return;
            const img = new Image();
            img.decoding = 'sync';
            img.src = src;
        });
    }

    function updateLightboxUI() {
        const mainImg = document.getElementById('lightboxImg');
        const counter = document.getElementById('lightboxCounter');
        const prevBtn = document.getElementById('lightboxPrevBtn');
        const nextBtn = document.getElementById('lightboxNextBtn');
        const hasMultiple = lightboxImages.length > 1;
        const targetSrc = lightboxImages[currentImgIndex];

        if (counter) {
            counter.textContent = lightboxImages.length ? (currentImgIndex + 1) + ' / ' + lightboxImages.length : '';
        }
        if (prevBtn) {
            prevBtn.classList.toggle('hidden', !hasMultiple);
        }
        if (nextBtn) {
            nextBtn.classList.toggle('hidden', !hasMultiple);
        }

        if (mainImg && targetSrc) {
            const token = ++loadToken;
            mainImg.loading = 'eager';
            mainImg.decoding = 'sync';

            const commitImage = function () {
                if (token !== loadToken) return;
                if (mainImg.getAttribute('src') !== targetSrc) {
                    mainImg.src = targetSrc;
                }
                // Force WebKit/Safari to recompute intrinsic aspect ratio after swap
                void mainImg.offsetWidth;
            };

            const loader = new Image();
            loader.decoding = 'sync';
            loader.onload = function () {
                if (typeof loader.decode === 'function') {
                    loader.decode().then(commitImage, commitImage);
                } else {
                    commitImage();
                }
            };
            loader.onerror = commitImage;
            loader.src = targetSrc;

            if (loader.complete && loader.naturalWidth > 0) {
                if (typeof loader.decode === 'function') {
                    loader.decode().then(commitImage, commitImage);
                } else {
                    commitImage();
                }
            }
        }

        preloadAdjacent(currentImgIndex);
    }

    function openLightbox(index) {
        const box = ensureLightboxOnBody();
        if (!box || !lightboxImages.length) return;
        currentImgIndex = Math.max(0, Math.min(index, lightboxImages.length - 1));
        box.classList.remove('hidden');
        document.documentElement.classList.add('tsf-lightbox-open');
        document.body.classList.add('tsf-lightbox-open');
        updateLightboxUI();
    }

    function closeLightbox() {
        const box = document.getElementById('customLightbox');
        if (!box) return;
        box.classList.add('hidden');
        document.documentElement.classList.remove('tsf-lightbox-open');
        document.body.classList.remove('tsf-lightbox-open');
    }

    function nextLightboxImage() {
        if (lightboxImages.length <= 1) return;
        currentImgIndex = (currentImgIndex + 1) % lightboxImages.length;
        updateLightboxUI();
    }

    function prevLightboxImage() {
        if (lightboxImages.length <= 1) return;
        currentImgIndex = (currentImgIndex - 1 + lightboxImages.length) % lightboxImages.length;
        updateLightboxUI();
    }

    window.openLightbox = openLightbox;
    window.closeLightbox = closeLightbox;
    window.nextLightboxImage = nextLightboxImage;
    window.prevLightboxImage = prevLightboxImage;

    window.addEventListener('keydown', function (e) {
        const box = document.getElementById('customLightbox');
        if (box && !box.classList.contains('hidden')) {
            if (e.key === 'Escape') closeLightbox();
            if (e.key === 'ArrowRight') nextLightboxImage();
            if (e.key === 'ArrowLeft') prevLightboxImage();
        }
    });

    const box = document.getElementById('customLightbox');
    if (box) {
        let touchStartX = 0;
        let touchStartY = 0;

        box.addEventListener('touchstart', function (e) {
            if (!e.changedTouches || !e.changedTouches.length) return;
            touchStartX = e.changedTouches[0].screenX;
            touchStartY = e.changedTouches[0].screenY;
        }, { passive: true });

        box.addEventListener('touchend', function (e) {
            if (!e.changedTouches || !e.changedTouches.length || lightboxImages.length <= 1) return;
            const deltaX = e.changedTouches[0].screenX - touchStartX;
            const deltaY = e.changedTouches[0].screenY - touchStartY;
            if (Math.abs(deltaX) > 45 && Math.abs(deltaX) > Math.abs(deltaY)) {
                if (deltaX < 0) {
                    nextLightboxImage();
                } else {
                    prevLightboxImage();
                }
            }
        }, { passive: true });
    }
})();
