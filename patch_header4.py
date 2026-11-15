import sys

with open('templates/base.html', 'r') as f:
    content = f.read()

target = """                    <div class="flex items-center text-stone-900 dark:text-stone-100 relative">
                        <span class="font-versailles text-4xl md:text-6xl tracking-widest relative z-10 top-2 md:top-4">the</span>
                        <span class="font-jupiter text-[10rem] md:text-[18rem] leading-[0.3] -mx-6 md:-mx-12 relative z-20" style="transform: translateY(-5%);">Slim</span>
                        <span class="font-versailles text-5xl md:text-7xl tracking-widest relative z-10 top-2 md:top-4">FATTY</span>
                    </div>"""

replacement = """                    <div class="flex items-baseline text-stone-900 dark:text-stone-100">
                        <span class="font-versailles text-2xl md:text-3xl tracking-widest z-10">the</span>
                        <span class="font-jupiter text-[5.5rem] md:text-[8rem] leading-none -mx-4 md:-mx-6 z-20 translate-y-2 md:translate-y-4">Slim</span>
                        <span class="font-versailles text-3xl md:text-5xl tracking-widest z-10">FATTY</span>
                    </div>"""

if target in content:
    content = content.replace(target, replacement)
    with open('templates/base.html', 'w') as f:
        f.write(content)
    print("Patched successfully")
else:
    print("Target not found")
