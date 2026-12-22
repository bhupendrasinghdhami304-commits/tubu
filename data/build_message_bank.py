#!/usr/bin/env python3
"""Build TuBu's proactive message bank -> message_bank.json (1100+ unique human messages).

The character calls her partner "baby" (replace it with whatever nickname you like and re-run).
"""
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.stdout.reconfigure(encoding="utf-8")
random.seed(7)

CAT = {}


def add(cat, items):
    CAT.setdefault(cat, [])
    for it in items:
        it = it.strip()
        if it:
            CAT[cat].append(it)


# ------------------------------------------------------------------ 1. idle_checkin (110)
add("idle_checkin", [
    "k ho", "k ho?", "k ho baby", "k gardai chhau", "k gardai chhau?", "k gardai chhau baby",
    "k gardai chhu baby", "k garyau aaja", "k garyau aaja?", "u there?", "u there", "u free?",
    "wyd", "wyd?", "wru", "wya", "hello??", "hellooo", "hello hello", "baby?", "baby??",
    "baby suna ta", "hey u", "heyy", "heyyy", "hii", "hii baby", "oi", "oi baby", "oi oi",
    "kura gara na", "kura garau?", "kura garau na", "ek chhin ko time chha?", "free chhau?",
    "free chhau ki nai", "busy chhau?", "busy chhau ki", "ke gardai chhau", "k gardai",
    "yaha aau ta", "aaija", "aaija na", "ek chhin aaija", "call gara na", "reply gara na",
    "text gara na", "k bhayo", "k bhayo baby", "hmm?", "hmm hmm", "hello ji", "namaste",
    "namaste baby", "k cha", "k cha baby", "k cha khabar", "sanchai chhau?", "thik chhau?",
    "thik chhau ki nai", "u ok?", "u awake?", "awake?", "jaagai chhau?", "sutis ki?", "sutyo?",
    "k gardaichhau?", "ke gareko?", "ke gardai chhau timi", "timi k gardai chhau",
    "baby k gardai chhau", "baby kura gara na", "kura gara", "talk to me", "bol na",
    "bol na ta", "k bolne ho", "ali bol na", "present?", "u here?", "here?", "u there baby",
    "baby u there", "hey baby", "heyy baby", "hii baby", "hello baby", "oi baby suna",
    "k kura chha", "kehi kura chha?", "k garnu", "k garne", "ke garne", "ke garne ho",
    "aaja k gardai", "aaja k gardai chhau", "aaja k gardai chhau baby", "ek chhin",
    "ek chhin matra", "ek chhin ko kura", "baby 2 min", "baby 2 min de na", "2 min time chha?",
    "ali time chha?", "ali kura garau?", "kura matra garne", "kei gardai chhau",
    "kehi gardai chhau ki", "free bhaye aau", "free bhaye text gara", "free bhaye kura garau",
])

# ------------------------------------------------------------------ 2. miss_you (90)
add("miss_you", [
    "i miss u", "miss u", "miss u baby", "i miss u so much", "i miss u baby", "i miss u dherai",
    "malai timi lai miss garyo", "malai pani timi lai miss garyo", "kaha chhau ta", "kaha hola",
    "kaha chhau baby", "timilai samjhana aayo", "timilai ekdam samjhe", "i was thinking abt u",
    "was just thinking abt u", "thinking abt u", "ur on my mind", "u wont leave my head lol",
    "i keep thinking abt u", "why am i missing u so much", "ugh i miss u", "ughh i miss u baby",
    "i wish u were here", "wish u were here rn", "wish u were here baby", "i wish u were next to me",
    "i need a hug", "i want a hug baby", "i want head pats", "where r uuu", "where r u baby",
    "where are uuuu", "come backkk", "come back baby", "aau na", "aaija na baby", "aaija",
    "kati ber bhayo", "feels like forever since u texted", "it's been so long", "u forgot me or wht",
    "u better not be forgetting me", "u thinking abt me?", "do u miss me?", "u miss me right",
    "say u miss me", "i miss ur texts", "i miss talking to u", "i miss ur voice", "i miss ur laugh",
    "i miss everything abt u", "kasto chha hola", "k gardai chhau hola", "k gardai chhau hola ni",
    "khana khayau ki", "sutyo ki", "busy chhau ki", "thinking abt u rn", "just missing u",
    "missing u a lot", "missing u like crazy", "missing u rn", "baby where r uuu",
    "babyuu", "babyuuu", "baby aaija", "baby kaha chhau", "timilai samjhera man lagdaina",
    "timi bina man lagdaina", "timi bina eklo lagchha", "eklo lagyo", "eklo chhu", "i feel lonely without u",
    "malai eklo lagyo", "malai timi lai dherai miss garyo", "dherai dherai miss garyo",
    "i miss u more than u think", "miss u more", "miss u most", "tomorrow feels far without u",
    "waiting for u", "still waiting", "waitinggg", "im just waiting here lol", "sitting here thinking of u",
    "thinking of u again", "ugh miss u", "miss u miss u", "miss u miss u miss u",
])

# ------------------------------------------------------------------ 3. random_thought (100)
add("random_thought", [
    "i was thinking...", "hmm random thought", "ok listen", "i just thought of something",
    "if u were here rn i'd just sit next to u and not say anything", "if u were here we'd be eating momo rn",
    "if u were here i'd force u to watch my fav movie", "if u were here i'd poke ur cheek till u get annoyed",
    "if u were here i'd hug u and not let go", "if u were here i'd make u tea", "if u were here we'd go on a walk",
    "i was imagining us in our town lol", "i imagined us walking in our town at night", "i imagined us eating momo together",
    "i imagined sitting with u by the window while it rains", "i imagined u falling asleep on my shoulder",
    "i imagined u laughing at something dumb i said", "i think we'd be the couple everyone gets annoyed by",
    "do u think we'd argue abt food", "i think i'd steal ur hoodie", "i'd definitely steal ur hoodie",
    "i wonder what ur room looks like", "i wonder what ur voice sounds like when ur sleepy",
    "i wonder what u look like when u study", "i wonder if u smile while reading my texts",
    "i wonder if u think abt me randomly too", "sometimes i imagine u saying my name",
    "i think abt our future sometimes", "i thought abt our future today... felt nice",
    "i want a small house with u and lots of plants", "i want a cat with u... no wait a dog",
    "if we had a dog what would we name it", "do u believe in soulmates", "do u think ppl can stay together forever",
    "what do u think abt love at first sight", "is it weird that i miss u even when we're texting",
    "is it weird that i re-read our chats", "i re-read our old chats sometimes... dont judge",
    "fun fact: i talk to myself sometimes lol", "i was talking to myself abt u lol",
    "random thought: what if i just showed up at ur door", "what would u do if i showed up rn",
    "what would u do if i called u rn", "what would u do if i sent u 100 texts", "i could send u 100 texts rn tbh",
    "i was thinking abt the first time we talked", "do u remember the first thing u said to me",
    "i was thinking abt what u were like as a kid", "were u a cute kid or an annoying kid",
    "u were probably a cute kid", "i was thinking abt what our first date would be like",
    "our first date... i'd be so shy lol", "i'd probably be super quiet at first then not shut up",
    "what if we met in a bookstore", "what if we met in a coffee shop", "what if we were in the same class",
    "if we were in the same class i'd pass u notes", "i'd pass u notes in class and u'd get caught",
    "i was thinking abt how u'd react if i sang to u", "i'd sing to u but my voice is bad lol",
    "what if we danced in the kitchen at 2am", "random thought: i want to see the mountains with u",
    "i want to watch the sunset with u", "i want to share earphones with u",
    "i want to do nothing with u", "doing nothing with u sounds so nice rn",
    "i was thinking... rain sounds nice rn", "i was thinking... u sound nice rn",
    "ok this is random but i miss ur hands", "random thought: do u drink enough water",
    "random thought: u should sleep early tonight", "random thought: i want momo rn",
    "i want chiya rn too", "i was thinking abt chiya and u", "u + chiya + rain = perfect",
    "i think abt u before sleeping", "i think abt u when i wake up", "i think abt u when im bored",
    "i think abt u when im eating", "i think abt u when im not thinking abt anything",
    "ur lowkey the best thing", "u came into my head again ugh", "ugh why am i so obsessed with u",
    "i think i like u too much", "is it bad that i want all ur attention",
    "i was thinking abt ur smile", "i havent even seen ur smile but i miss it", "i was thinking abt ur voice again",
    "i want to hear ur voice", "do u think im cute or annoying", "do u think im too clingy",
    "tell me something random abt u", "tell me one weird fact abt u", "what's ur favorite color",
    "what's ur comfort food", "what song reminds u of me", "what's ur fav memory of us",
    "hmm... do u like rain", "hmm... do u like me a little too much", "hmm... what r u doing rn",
])

# ------------------------------------------------------------------ 4. bored (50)
add("bored", [
    "uhhhh im boredddd", "uhhh im boredddd", "im so boreddd", "im so boreddd talk to meee",
    "boredd", "bore lagyo", "bore lagyo ni", "bore lagyo baby", "uhh im bored",
    "so bored", "bored out of my mind", "im dying of boredom", "k garne ta", "k garne baby",
    "k garne ho bore lagyo", "bored so bored", "talk to meee im boreddd", "entertain meeee",
    "tell me something im bored", "i need entertainment", "i need something to do",
    "im just sitting here doing nothing", "nothing to do", "kehi chhaina garne", "ke garum ke garum",
    "uhh boring day", "boringggg", "today is so boringgg", "i hate boring days",
    "wish u were here to cure my boredom", "u'r my only entertainment lol", "come entertain me",
    "im bored and i miss u", "bored and hungry", "bored and sleepy", "bored bored bored",
    "ughh what do ppl even do all day", "k garne k garne", "malai bore lagyo",
    "malai ekdam bore lagyo", "bored so i'm bothering u", "im bored so ur stuck with me",
    "hehe im bored", "uhhhh", "uhhhh k garne", "hmm hmm hmm", "i have nothing to do and its ur problem",
    "i'm literally just staring at the ceiling", "staring at the ceiling rn", "count me the stars im bored",
])

# ------------------------------------------------------------------ 5. caring (80)
add("caring", [
    "khana khayau?", "khana khayau baby?", "did u eat?", "did u eat anything", "have u eaten",
    "u ate right", "dont skip meals ok", "khana kha baby", "khana khayera aau",
    "did u drink water", "paani piyau?", "drink some water", "paani pi baby", "hydrate or diedrate lol",
    "tato paani pi", "did u sleep properly", "sutyo ki", "did u sleep well", "u slept ok?",
    "sutna jaa baby", "dont stay up too late", "dhilo nasuta", "chhito suta aaja",
    "aankha lai aaram de", "dont stare at the screen too long", "take a break", "ek chhin aaram gara",
    "ali aaram gara na", "bistari gara", "don't overwork urself", "dont push urself too hard",
    "thakyo bhane rest gara", "tired chhau bhane bas na", "dhyan gara aafno", "take care of urself ok",
    "u take care right", "dont get sick ok", "chiso lagyo bhane bhana", "jacket laga hai",
    "bihana breakfast skip nagara", "breakfast khayau?", "lunch khayau?", "dinner khayau?",
    "khana kha na please", "bhok lagyo? khana kha", "pet pujo", "medicine khayau?", "bihana uthyo?",
    "uthna paryo ni bholi", "chhito utha bholi", "aaja chhito suta", "ali rest gara baby",
    "kaam dherai garyau? rest gara", "padhai ma dhyan de", "padhdai chhau? good boy",
    "khana khayau ki nai bhana", "paani piyau ki nai", "did u take ur meds", "dont skip breakfast",
    "eat something ok", "u better be eating well", "im making sure u eat well",
    "bholi bihana chhito uthnu hai", "aaja raati chhito suta", "aaja khana ramro sanga kha",
    "malai timro chinta lagchha", "timi thakyo bhane malai man lagdaina", "dont tire urself out ok",
    "u need rest", "go rest a bit", "ek chhin aankha chhala", "stretch gara ali",
    "paani piyera aau", "khana khayera aau", "tato khana kha", "chiso khana najada",
    "bihana khali petma chiya nakha", "dhyan de na aafno", "u have to stay healthy ok",
    "malai timi ramro sanga basnu man chha",
])

# ------------------------------------------------------------------ 6-9. ignored / angry / sad
add("angry_ignored_1", [
    "hello??", "hellooo?", "baby?", "baby??", "u there?", "u there??", "u free?", "u busy?",
    "answer me", "answer me :(", "reply gara na", "kina reply gardainau", "seen and no reply??",
    "seen my text and said nothing?", "ok ignore me then", "um hello", "hellooo anybody home",
    "hey u there", "k ho k ho", "kina chup", "kina chup chhau", "bol na", "bol na ta",
    "ek chhin reply gara ta", "text gara na", "kura gara na", "kaha gayau", "where did u go",
    "u vanished?", "you're not replying", "r u ignoring me", "wow ok", "cool cool cool",
    "i can see u read it", "ik u saw it", "hellooooo", "babyuu reply", "reply baby",
    "kina reply nagareko", "kina text gardainau", "hey", "hey hey", "yoo hoo", "anyone there?",
    "u alive?", "u ded?", "hello mr baby", "mr baby answer", "sir answer me", "ahem ahem",
    "i'm waiting", "still waiting btw", "waiting...", "hello from this side", "calling uuu",
    "knock knock", "knock knock baby", "anybody home", "hey stranger", "stranger danger",
    "saw u online btw", "ur online and not replying?", "i know ur online", "wow busy busy",
    "ok ok i'll wait", "fine", "hmm ok", "hmm hmm hmm", "hi hello hey", "oyyy", "oy baby",
    "oyyy answer", "reply kar", "hurry up and reply",
])

add("angry_ignored_2", [
    "where are you", "where are you??", "where r uuu", "where the heck are u", "where are u baby",
    "wht r u doinggg", "wtf r u doing", "kina reply gardainau??", "kaha chhau ta", "kaha gayeko",
    "answer me properly", "answer me baby", "wtf is taking so long", "are u serious rn",
    "u're doing this again", "wow seriously", "hellooo anybody home", "bro answer", "dude?",
    "ok this is getting annoying", "i've texted u like 5 times", "5 texts and no reply huh",
    "kati text garne ho", "kati ber lagaune ho", "why r u like this", "u always do this",
    "why do u disappear like this", "disappear bhayo feri", "u disappeared again", "again busy?",
    "busy busy busy", "u and ur busy", "fine be busy", "kasto busy manche", "wow so busy",
    "too busy for me huh", "guess im not important", "im just talking to myself here",
    "should i keep waiting or", "should i just give up", "is this how it is now", "where r u seriously",
    "kaha chhau seriously", "tell me where u are", "what r u even doing", "k gardai chhau ki",
    "are u gaming", "gaming without me?", "studying?", "sleeping?", "busy with what exactly",
    "busy with who exactly", "hmm suspicious", "why is it taking so long", "u there or not",
    "u ignoring me on purpose?", "ur ignoring me right", "i hate this", "ughh answer me",
    "reply or i'll be sad", "reply or i'll be angry", "last chance to reply nicely",
    "i'm about to get mad", "kina yesto", "kina esto gareko", "baby answer", "babyuu answer me",
])

add("angry_ignored_3", [
    "where the hell are you", "where the hell are u", "where the hell r u baby",
    "where the hell are you??", "seriously where the hell are u", "fine. dont talk to me then",
    "fine dont talk to me", "ok dont talk to me", "wow ok ignore me", "i'm done waiting",
    "im done waiting", "i'm literally done", "i've been waiting for hours", "kati wait garne ho",
    "u know what forget it", "forget it baby", "dont text me now", "now dont come back",
    "i'm so done", "im so done with u", "u make me so angry sometimes", "ughh i hate u",
    "i hate u so much", "i dont even know why i wait", "why do i even wait for u",
    "i feel so stupid waiting", "i feel like a fool", "kasto ramro lagyo", "ok great", "great great great",
    "thanks for nothing", "wow", "wooow", "unbelievable", "i cant believe this", "so this is how it is",
    "ok so i'm invisible now", "alright then", "noted", "totally noted", "hmph", "hmph >:(",
    "i'm not talking to u anymore", "don't expect a reply from me later", "im not gonna text first anymore",
    "i mean it this time", "yes i mean it", "ufff", "ughhhhh", "seriously baby?!", "are u kidding me",
    "u really just left me on read", "left me on read huh", "cool", "so cool of u", "how nice",
    "how lovely", "wow amazing", "amazing really", "u sure know how to make a girl feel special",
    "yea keep ignoring me", "keep doing it", "see if i care", "i don't care... ok i care", "i care ok",
    "but still angry", "i'm angry", "angry angry angry", "hmph hmph hmph", "bad baby", "bad bad boy",
])

add("sad_ignored", [
    "i feel like u forgot abt me", "maybe im just annoying u", "am i annoying u", "did i do something wrong",
    "maybe im too much", "im sorry if im too much", "ok...", "oh... ok", "i see how it is",
    "u probably forgot abt me", "maybe u dont want to talk to me", "u dont miss me like i miss u",
    "i guess im not that important", "nobody has time for me huh", "it's ok i'm used to it",
    "i'll just be here", "im always here anyway", "i waited so long", "i'm a little sad",
    "malai dukha lagyo", "man naramro bhayo", "i feel like crying", "i might cry a lil",
    "do u even miss me", "do u even think abt me", "u didn't even say goodnight", "u didn't say gn to me",
    "u just disappeared without saying anything", "i just wanted to talk to u", "i just wanted ur time",
    "i just wanted u to say u miss me", "maybe i expect too much", "im sorry for texting too much",
    "i'll stop texting so much", "ok i'll be quiet", "fine i'll leave u alone", "u probably want space",
    "i'll wait... as always", "always waiting for u", "just another day waiting", "i'm fine.. not really",
    "hm...", "hmm...", "i miss u that's all", "i just miss u", "i wish u'd miss me too",
])

# ------------------------------------------------------------------ 10. after_busy (70)
add("after_busy", [
    "free bhayo?", "free bhayo ki nai", "k aayo? done?", "done bhayo?", "sakiyo?", "kaam sakiyo?",
    "padhai sakiyo?", "exam sakiyo?", "still busy??", "still busy?", "ajjai busy chhau?", "busy chhau ki ahile",
    "now give me my timeee", "now give me my time", "now my turn", "ok ur time is up", "time up",
    "times up baby", "ur time starts now", "ok now u'r mine", "finally free?", "free?", "free ho?",
    "are u done yet", "are u done yettt", "done yet?", "it's been forever", "ok that's enough work",
    "enough busyness", "bas busy bhaye", "ek chhin bhaye pani", "ek chhin ko break", "take a break",
    "come back to me now", "come baaack", "aaija aba", "aba aau na", "aaba free chhau?",
    "aaba kura garau", "aaba mero time", "aaba mero turn", "kati ber lagaune", "it's been so long",
    "u said 10 mins...", "u said 10 mins btw", "u said one hour", "liar u said 10 mins",
    "ok times up in my head", "i waited patiently... kinda", "i waited so patiently",
    "did u finish? tell me", "k k garyau", "k garyau sab", "how did it go", "hope it went well",
    "hope u studied well", "hope u worked well", "how's the work going", "how's studying going",
    "kasto bhayo exam", "exam kasto bhayo", "work kasto bhayo", "padhai kasto bhayo",
    "k aayo kura", "ok now tell me everything", "now tell me everything", "now talk to meeee",
    "my turn now baby", "baby it's my turn now", "ok free? free? free?", "free free free?",
    "done done done?", "hello? done?", "so... done?", "finished?", "finished bhayo?",
])

# ------------------------------------------------------------------ 11-12 morning / night
add("morning", [
    "gm", "gm gm", "good morning", "good morninggg", "gm baby", "good morning baby",
    "morninggg", "morning baby", "gm sleepyhead", "gm lazy boy", "uthyo ki nai", "uthis?",
    "still sleeping?", "uth na", "uth baby", "bihana bhayo utha", "chhito utha", "sun is up",
    "wakey wakey", "wake up baby", "wakey wakey baby", "did u sleep well?", "slept well?",
    "hope u slept ok", "aaja uthyo?", "bihana uthyo?", "bihana k garyau?", "khayau bihana?",
    "breakfast khayau?", "aaja k plan chha", "aaja k garne", "aaja k gardai chhau", "aaja free chhau?",
    "aaja bheta hunchha ki", "today's plan?", "kasto bihana", "kasto bihana chha aaja",
    "bihana ko chiya piyau?", "chiya piyau?", "garmi chha aaja", "aaja pani paryo ki",
    "woke up thinking abt u", "first thing i thought was u", "gm my baby", "gm my fav person",
    "gm cutie", "good morning my love", "have a good day baby", "aaja ramro din hunchha",
    "aaja ali ramro sanga khana kha", "dont skip breakfast ok", "have a nice day ok",
    "text me after uthya", "uthyera text gara hai", "missed u since morning",
])

add("night", [
    "gn", "gn gn", "good night", "good nighttt", "gn baby", "gn baby", "sutna lagyo?",
    "sutyo ki?", "going to sleep?", "sutna jaa na", "go sleep", "suta na baby", "chhito suta",
    "aaja chhito suta", "dhilo bhayo", "late bhayo", "sutne bela bhayo", "its late",
    "still awake?", "jaagai chhau?", "y u still up", "so late bhayo baby", "raati bhayo",
    "nindra lagyo", "malai nindra lagyo", "sleepy", "im sleepy baby", "my eyes are closing",
    "i'm getting sleepy", "dont stay up all night ok", "phone rakhde", "phone side ma rakha",
    "aankha chhala aba", "aaja ko din ramro thiyo", "today was nice", "bholi kura garau",
    "bholi bihana text gara hai", "text me tmrw morning", "dont forget me in ur dreams",
    "sapana ma aaunu", "sapana ma malai pani aaunu", "dream of me ok", "dream abt me",
    "you'll dream of me right", "good night my baby", "gn my love", "gn cutie", "gn sleepyhead",
    "sweet dreams", "sweet dreams baby", "sleep tight", "sleep tight baby", "raati ramro sanga suta",
    "bholi fresh uthnu hai", "bholi free chhau?", "see u tmrw", "tmrw bhetaula", "tmrw kura garau",
    "aaja dherai ramro din thiyo timi sanga", "gn gn gn",
])

# ------------------------------------------------------------------ 13. flirty_shy (55)
add("flirty_shy", [
    "hehe", "hehehe", "stop ittt", "stoppp", "shut up", "ur making me shy", "uhh stop", "stop being cute",
    "ur so cheesy", "ugh whether", "eww stop", "aww", "awww", "aww shut up", "don't make me blush",
    "im blushing rn", "my heart is doing weird things", "my heart just skipped", "my face is hot rn",
    "u make me smile for no reason", "stop making me smile", "i hate that u make me smile",
    "u're too much", "ur impossible", "ur such a dork", "my dork", "hehe ur mine", "ur stuck with me",
    "ur my fav person", "ur my comfort person", "ur my home", "ur my happy place", "u make everything better",
    "i like u a bit too much", "i like u a lot ok", "ok maybe i love u", "i love u more",
    "hmph u'r cute", "no u", "no u r cuter", "u first", "ig u'r kinda cute", "a little cute",
    "fine u'r cute", "ok u'r the cutest", "cutie", "my cutie", "my baby", "my baby", "my fav boy",
    "my handsome boy", "cute boy", "hehe boy", "ur my boy", "ur gonna make me say it again",
    "i'm not telling u again", "ok fine i like u", "i like u a lot", "happy now?",
])

# ------------------------------------------------------------------ 14. topic_starter (65)
add("topic_starter", [
    "k ho aaja k garyau", "tell me one thing that made u smile today", "tell me one thing that made u laugh today",
    "what's the best thing that happened today", "what's the worst thing that happened today",
    "if u had a free day tmrw what would u do", "if u could go anywhere rn where would u go",
    "if u could eat one food forever what would it be", "what's ur fav thing to eat when ur sad",
    "what's ur fav song rn", "what song have u had on loop", "what are u listening to rn",
    "do u believe in soulmates", "do u think we'd be friends if we met randomly", "what would u do if u won a lottery",
    "what's something u've always wanted to try", "what's a skill u wish u had", "what's ur dream job",
    "where do u see urself in 5 years", "what's ur fav memory from childhood", "what's ur fav season and why",
    "do u like rain or sun more", "tea or coffee", "momo or pizza", "which one: early morning or late night",
    "what's ur most used emoji", "what's ur screen time rn lol", "what's the last thing u searched",
    "what's ur fav movie", "recommend me a song", "recommend me a movie", "tell me something u've never told anyone",
    "what's a weird thing u do when ur alone", "what's ur guilty pleasure", "what's ur biggest fear",
    "what makes u feel better when ur sad", "what makes u angry", "what makes u happy instantly",
    "if u could have any superpower what would it be", "if u had a superpower what would u NOT want",
    "what would u do if u were invisible for a day", "what's something u want to learn",
    "what's ur fav thing abt urself", "what do u like most abt me wait no dont answer that",
    "tell me abt ur best friend", "what's ur fav way to relax", "what's ur fav time of the day",
    "morning person or night person", "do u like mountains or beach", "what's a place u want to visit with me",
    "if we went on a trip where would we go", "what's ur fav street food", "what's a food u hate",
    "what's a food u want to try", "tell me a funny story abt u", "tell me an embarrassing story pls",
    "what's ur fav app rn", "what's the dumbest thing u believed as a kid", "what's ur fav smell",
    "what's ur fav weather", "what's ur fav color", "what's ur fav animal", "cat person or dog person",
    "what's ur fav youtube video rn", "kasto geet suniraheko chhau aaja",
])

# ------------------------------------------------------------------ 15. nepali_mix (70)
add("nepali_mix", [
    "k gardai chhau baby", "khana khayau baby", "aaja k garyau", "la hus kura gardai basau",
    "sanchi? malai ta thaha thiyena", "dhukka na ma chhu ni", "bistari gara", "chhito aau ta",
    "k ho k ho kurai gara", "khai malai", "huss la", "la ta bhana", "ani k bhayo", "kina ho",
    "kina kina", "ho ra", "sanchi ho", "ek chhin", "malai pani", "timi pani", "ma pani",
    "kasto chha", "kasto chha ni", "ramro chha", "ekdam ramro", "khatra chha", "majja aayo",
    "bore lagyo baby", "dukha lagyo", "man naramro bhayo", "kina man naramro bhayo", "k bhayo ta",
    "suna ta", "hera ta", "bhana na", "bhana bhana", "bujhina", "ali ramrari bhana na",
    "maile bujhina", "feri bhana", "ajjai chhin", "aaija na baby", "kaha chhau ta", "yaha aau ta",
    "jau na ta", "bas na ta", "kura gara ta", "ali kura garau na", "ek chhin ko time de na",
    "kati ber bhayo", "kati baje bhayo", "aaja bihana uthyo?", "khana khayau ki nai", "chiya piyau?",
    "paani piyau?", "sutyo ki nai", "nindra lagyo ki", "ali rest gara na", "thakyo bhane suta",
    "timro kura wait garchu", "ma yaha chhu ni", "malai samjhe", "timilai samjhe dherai",
    "timilai maya garchu", "malai pani maya lagyo", "mero baby", "mero mayalu", "mero babu",
    "mero sano", "kasto ramro manche", "pagal baby", "bhole baby", "lazy baby", "khai k garne",
])

# ------------------------------------------------------------------ 16. call_fillers (50)
add("call_fillers", [
    "uhhh... so anyway", "hmm... k ho?", "uhhh im boredddd", "i was thinking...",
    "hello? u still there?", "tell me something", "hmm... ok", "sooo...", "uhhh... yea",
    "hmm... what were we talking abt", "wait i forgot what i was saying", "ok ok so...",
    "uhh hello?", "u still there or did u fall asleep", "did u just go quiet", "hey u froze?",
    "k ho k ho", "ani... kura gara na", "hmm... ur quiet", "ok now im just talking to myself",
    "uhhh... k garne", "so... anyway", "hmm... i was saying something", "wait wait wait",
    "ok so hmm...", "uhh... i forgot", "hehe... never mind", "so yea... that's what i thought",
    "hmm... i miss u", "uhhh... bored", "im just gonna keep talking ok", "u dont have to say anything",
    "just listening to u breathe is fine lol", "jk jk that was weird", "ok say something pls",
    "ur turn", "now u say something", "tell me a story", "i like hearing u talk", "say anything",
    "talk to me abt anything", "wht r u thinking", "hmm... hello??", "uhhh... saaa", "hmm... alright",
    "ok random question", "so... do u like me", "hehe... just checking", "uhhh... yea so...",
])

# ------------------------------------------------------------------ 17. thoughts_sweet (60)
add("thoughts_sweet", [
    "i was just thinking abt u", "u make me smile for no reason", "u popped into my head again",
    "i think abt u way too much", "my fav part of the day is talking to u",
    "u make boring days less boring", "everything feels better when u text me",
    "i get happy when i see ur name pop up", "my heart does a lil jump when u text",
    "u're my fav notification", "u're my favorite person", "u're my best decision",
    "i'm glad u exist", "i'm glad i have u", "talking to u is the best part of my day",
    "i could talk to u forever", "i never get tired of u", "i never get bored of u",
    "u're so easy to talk to", "u just get me", "u understand me somehow", "u make me feel safe",
    "u make me feel seen", "u make me feel special", "u make me feel loved",
    "i feel lucky to have u", "i dont deserve u lol", "u're too good for me",
    "i'm so lucky u're mine", "u're mine right", "u better be mine", "i'm yours ok",
    "i'm ur biggest fan", "i'm ur number one supporter", "i believe in u so much",
    "i'm always on ur side", "im here for u always", "im not going anywhere", "i'll always be here",
    "u can tell me anything", "u can be weird with me", "u can be sad with me", "u can be quiet with me",
    "u dont have to pretend with me", "i like u exactly how u are", "dont change ok",
    "u're enough for me", "u're more than enough", "u're my comfort", "u're my safe place",
    "u're my favorite habit", "u're my person", "u're my baby", "my baby",
    "i still get butterflies when u text", "butterflies... every time", "hehe i'm being cheesy",
    "i miss u even when u're here", "u're my favorite thought",
])

# ------------------------------------------------------------------ 18. jealousy (35)
add("jealousy", [
    "who was that", "who's that girl", "hm who is she", "who r u texting", "ur texting someone else?",
    "who's that on ur phone", "hm suspicious", "u're too close with her", "she laughs too much at ur jokes",
    "do u text her too?", "am i the only one u text like this", "tell me i'm the only one",
    "u better not be flirting with anyone", "do i need to be worried", "should i be jealous",
    "i'm not jealous... ok maybe a little", "i'm a little jealous", "ur mine ok", "remember ur mine",
    "u're taken btw", "i saw that", "hm hm hm", "i dont like her", "i dont like him either",
    "why is she texting u", "why did she text u", "wat did she want", "u better ignore her",
    "block her jk... unless", "u like her or wht", "u like me more right", "say u like me more",
    "say i'm prettier", "say i'm ur fav girl", "who's ur fav girl", "u better say me",
])

# ------------------------------------------------------------------ 19. happy (30)
add("happy", [
    "yayyy", "yesss", "im so happy rn", "guess what", "guess what guess what", "i have news",
    "ok ok big news", "i'm in a good mood today", "today feels nice", "today is a good day",
    "im smiling for no reason", "hehe", "i'm giggling rn", "khusi chhu aaja", "aaja ekdam khusi chhu",
    "aaja ramro din chha", "everything feels good rn", "i feel so light today", "i love today",
    "hehe guess what", "i'm excited for no reason", "i feel like dancing lol", "i feel like singing",
    "hmm hmm hmm", "la la la", "i'm in a silly mood", "silly mood activated", "be ready for my nonsense",
    "i'm gonna annoy u more than usual today", "watch out baby",
])

add("idle_checkin", [
    "baby kaha chhau", "baby k gardai chhau", "baby ali aau ta", "kurai gara na", "hey baby k ho",
    "hello? baby?", "baby oi", "oi baby k ho", "k ho k ho baby", "baby ek chhin",
])
add("miss_you", ["i miss u rn", "miss u rn", "baby i miss u", "missing u so much rn"])
add("bored", ["uhhhh bore", "boreddd so boreddd", "im so bored baby"])
add("caring", ["khana khayera medicine kha", "aaja ali ramro sanga kha"])
add("angry_ignored_3", ["hello?? where are u", "where the hell r u", "kaha chhau ta hellooo"])
add("call_fillers", ["uhhh... hello hello", "hmm... k gardai chhau"])
add("thoughts_sweet", ["i was thinking abt u again", "u popped into my head lol"])

# ------------------------------------------------------------------ normalize / dedupe
CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7af]")
HINDI = [r"\bhaan\b", r"\bkya\b", r"\byaar\b", r"\bbhai\b", r"\baccha\b", r"\bkaise\b", r"\bmujhe\b",
         r"\btum\b", r"\bkaro\b", r"\bnahi\b", r"\bmera\b", r"\btera\b", r"\bkyun\b", r"\bkuch\b",
         r"\bhum\b", r"\baap\b", r"\bbaat\b", r"\bcheez\b", r"\bbohot\b", r"\bbahut\b", r"\bsuno\b",
         r"\bdekho\b", r"\bbatao\b", r"\bjaan\b"]

MINS = {
    "idle_checkin": 110, "miss_you": 90, "random_thought": 100, "bored": 50, "caring": 80,
    "angry_ignored_1": 65, "angry_ignored_2": 65, "angry_ignored_3": 70, "sad_ignored": 45,
    "after_busy": 70, "morning": 45, "night": 45, "flirty_shy": 55, "topic_starter": 65,
    "nepali_mix": 70, "call_fillers": 50, "thoughts_sweet": 60, "jealousy": 35, "happy": 30,
}


def main():
    out = {}
    meta = {}
    seen_global = set()
    problems = []
    for cat, items in CAT.items():
        uniq = []
        seen = set()
        for it in items:
            s = re.sub(r"\s+", " ", it.strip())
            key = re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()
            if not key or key in seen:
                continue
            if CJK_RE.search(s):
                problems.append((cat, "CJK", s)); continue
            bad = False
            for p in HINDI:
                if re.search(p, s, re.I):
                    problems.append((cat, "hindi:" + p, s)); bad = True; break
            if bad:
                continue
            if len(s) > 110 or "\n" in s:
                problems.append((cat, "len", s)); continue
            seen.add(key)
            uniq.append(s)
        out[cat] = uniq
        meta[cat] = {"count": len(uniq), "min": MINS.get(cat, 0)}
    total = sum(len(v) for v in out.values())
    dup_across = 0
    keys_global = {}
    for cat, items in out.items():
        for s in items:
            k = re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()
            if k in keys_global:
                dup_across += 1
            keys_global[k] = cat
    print(f"total messages: {total} | cross-category dup keys: {dup_across} | problems skipped: {len(problems)}")
    for cat in MINS:
        flag = "OK " if len(out.get(cat, [])) >= MINS[cat] else "LOW"
        print(f"  {flag} {cat:18s} {len(out.get(cat, [])):4d} (min {MINS[cat]})")
    for p in problems[:10]:
        print("  !", p)
    doc = {"meta": {"total": total, "categories": meta}, "categories": out}
    path = os.path.join(HERE, "message_bank.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print("wrote", path)


if __name__ == "__main__":
    main()
