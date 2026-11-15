import sys

with open('templates/base.html', 'r') as f:
    content = f.read()

target = """                    <div class="flex items-baseline text-stone-900 dark:text-stone-100">
                        <span class="font-versailles text-2xl md:text-3xl tracking-widest relative z-20 mr-1 md:mr-2">the</span>
                        <span class="font-jupiter text-[5.5rem] md:text-[8rem] leading-none -mx-2 md:-mx-3 relative z-10 translate-y-3 md:translate-y-5">Slim</span>
                        <span class="font-versailles text-3xl md:text-5xl tracking-widest relative z-20 ml-1 md:ml-2">FATTY</span>
                    </div>
                    <img src="{% static 'sentient_donut.png' %}" class="h-24 w-24 md:h-36 md:w-36 object-contain ml-2 md:ml-4" alt="Logo Sentient Donut" data-pin-no-hover="true">"""

replacement = """                    <div class="flex items-center text-stone-900 dark:text-stone-100">
                        <span class="font-versailles text-2xl md:text-3xl tracking-widest relative z-20 mr-1">the</span>
                        <span class="font-jupiter text-[4.5rem] md:text-[6rem] leading-none -mx-2 md:-mx-3 relative z-10 translate-y-1 md:translate-y-2">Slim</span>
                        <span class="font-versailles text-3xl md:text-4xl tracking-widest relative z-20 ml-1">FATTY</span>
                    </div>
                    <img src="{% static 'sentient_donut.png' %}" class="h-16 w-16 md:h-20 md:w-20 object-contain ml-2 md:ml-3" alt="Logo Sentient Donut" data-pin-no-hover="true">"""

if target in content:
    content = content.replace(target, replacement)
    with open('templates/base.html', 'w') as f:
        f.write(content)
    print("Patched successfully")
else:
    print("Target not found")
