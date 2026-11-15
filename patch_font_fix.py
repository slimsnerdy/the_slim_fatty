import sys

with open('templates/base.html', 'r') as f:
    content = f.read()

target = """                    <div class="flex items-center text-stone-900 dark:text-stone-100">
                        <span class="font-versailles text-2xl md:text-3xl tracking-widest relative z-20 mr-1">the</span>
                        <span class="font-jupiter text-[4.5rem] md:text-[6rem] leading-none -mx-2 md:-mx-3 relative z-10 translate-y-1 md:translate-y-2">Slim</span>
                        <span class="font-versailles text-3xl md:text-4xl tracking-widest relative z-20 ml-1">FATTY</span>
                    </div>"""

# I will check what font it used *before* the first header modification
