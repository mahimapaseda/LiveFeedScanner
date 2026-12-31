# LiveFeed Dashboard: factory PC එකට

Conveyor එකට උඩින් සවි කරපු camera එකකින් item එකින් එක බලනවා. දැන් යන product එක ඔබ තෝරනවා. වෙනත් එකක් ආවොත් (එකම packet එකේ වෙනත් රසයක් හෝ බරක් වුණත්) alert එකක් එනවා.

> **මේක beta එකක්.** තාම test කරලා තියෙන්නේ simulate කරපු packets වලින් විතරයි. ඇත්ත products, conveyor එකක් හෝ CCTV එකක් එක්ක test කරලා නෑ. විශ්වාස කරන්න කලින් ඔබේ products වලින් පරීක්ෂා කරන්න.

| ප්‍රතිඵලය | Screen | Sound |
|---|---|---|
| හරි | කොළ | නෑ |
| REJECT | රතු, photo එකත් එක්ක | Beep |
| පරීක්ෂා කරන්න | කහ | වෙනස් beep එකක් |
| ස්කෑන් වෙන්නේ නෑ | මුළු screen එකම රතු | දිගටම alarm |

## Install කරන විදිහ

1. [Releases](https://github.com/mahimapaseda/LiveFeedScanner/releases) එකෙන් `LiveFeedDashboard-Setup-….exe` එක download කරලා run කරන්න.
2. Windows එකෙන් warning එකක් පෙන්නුවොත් **More info → Run anyway** ඔබන්න. Installer එක code-sign කරලා නැති නිසයි ඒක එන්නේ.
3. Windows power settings වලින් sleep එක off කරන්න.

අවම PC එක: Windows 10/11 64-bit, cores 4ක් (Intel i3 8th gen මට්ටම), RAM 8GB, SSD. Graphics card එකක් ඕන නෑ.

## Set up කරන පිළිවෙළ

1. **සැකසුම් → කැමරාව:** camera address එක දෙන්න.
2. **සැකසුම් → හිස් බෙල්ට් එක:** belt එක හිස් කරලා, දුවද්දී button එක ඔබන්න. Camera එක හෝ light එක වෙනස් වුණොත් ආයෙත් කරන්න.
3. **සැකසුම් → බලන කොටස:** belt එක විතරක් තෝරන්න.
4. **භාණ්ඩ → අලුත් භාණ්ඩයක් → බෙල්ට් එකෙන් උගන්වන්න:** හරි item එක දෙපැත්තට හරවලා 10 වතාවක් යවන්න.
5. තියෙන්නම ඕන වචන බලන්න. **රසය සහ බර** තෝරලා තියෙන්න ඕන.
6. **සජීවී:** product එක තෝරලා ස්කෑන් කිරීම අරඹන්න.

## Office එකට සම්බන්ධ කරන විදිහ

**සැකසුම් → LiveFeed Admin** එකේ [Admin server](../admin/README.md) එකේ ලිපිනය සහ factory key එක දෙන්න. ඊට පස්සේ items එකතු කරන්නේ, නම් වෙනස් කරන්නේ සහ මකන්නේ office එකෙන්. Belt එකෙන් ඉගැන්වීම මෙතනදීමයි. Office එකේ වෙනස්කම් එන්නේ line එක නැවැත්තුවම. Internet නැති වුණත් ස්කෑන් කිරීම දිගටම යනවා, ගණන් පස්සේ යනවා. ස්කෑන් කරපු items වල photos PC එකෙන් පිටට යන්නේ නෑ.

## ඔබේ products වලින් පරීක්ෂා කරන්න

හරි items 20ක්වත්, වැරදි රසයකින් සහ බරකින් 20 ගානේවත් යවන්න. **ඉතිහාසය** එකේ එකින් එක "හරි එකක් / වැරදි එකක්" කියලා ලකුණු කරලා report එක (CSV) ගන්න. මේ දත්ත පස්සේ AI එක ඔබේ products වලට train කරන්නත් ඕන වෙනවා.

## CCTV camera එක ගන්නකොට

- RTSP / ONVIF තියෙන, wired (PoE), 4MP, 25fps හෝ වැඩි එකක්
- **Manual shutter 1/500s හෝ වේගවත්**, manual focus. නැත්නම් චලනය වෙන label එක blur වෙනවා
- Belt එකට කෙලින්ම උඩින්, ස්ථාවර LED light එකක් එක්ක

## සීමා

- රසය camera එකට පේන පැත්තේ නැත්නම් වෙන් කරන්න බෑ.
- සිංහල අකුරු කියවන්නේ නෑ. සිංහල විතරක් තියෙන labels මුද්‍රණයේ පෙනුමෙන් සංසන්දනය කරනවා, ඒක අඩු විශ්වාසයි.
- Items අතර පරතරයක් ඕන. තත්පරයකට items 2ක් විතර බලන්න පුළුවන්.
- මේක quality check එකක්. Safety system එකක් නෙමෙයි.

Data තියෙන්නේ `C:\ProgramData\LiveFeedScanner` එකේ. Program එක uninstall කළත් ඒවා මැකෙන්නේ නෑ. වෙන PC එකකට යන්න **සැකසුම්** වලින් backup එකක් ගන්න.
