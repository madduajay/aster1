"""City coverage for Aster's generated local demonstration catalog."""

# Principal airport codes are lookup aliases, not a claim of current service.
US='''New York|JFK|e
Los Angeles|LAX|p
Chicago|ORD|c
Houston|IAH|c
Phoenix|PHX|a
Philadelphia|PHL|e
San Antonio|SAT|c
San Diego|SAN|p
Dallas|DFW|c
San Jose|SJC|p
Austin|AUS|c
Jacksonville|JAX|e
Fort Worth|DFW|c
Columbus|CMH|e
Indianapolis|IND|e
San Francisco|SFO|p
Seattle|SEA|p
Denver|DEN|m
Washington|IAD|e
Boston|BOS|e
Nashville|BNA|c
Oklahoma City|OKC|c
El Paso|ELP|m
Las Vegas|LAS|p
Detroit|DTW|e
Memphis|MEM|c
Portland|PDX|p
Louisville|SDF|e
Baltimore|BWI|e
Milwaukee|MKE|c
Albuquerque|ABQ|m
Tucson|TUS|a
Fresno|FAT|p
Sacramento|SMF|p
Kansas City|MCI|c
Atlanta|ATL|e
Miami|MIA|e
Raleigh|RDU|e
Omaha|OMA|c
Minneapolis|MSP|c
New Orleans|MSY|c
Wichita|ICT|c
Cleveland|CLE|e
Tampa|TPA|e
Bakersfield|BFL|p
Aurora|DEN|m
Honolulu|HNL|h
Anaheim|SNA|p
Santa Ana|SNA|p
Riverside|ONT|p
Corpus Christi|CRP|c
Lexington|LEX|e
Henderson|LAS|p
Stockton|SCK|p
Saint Paul|MSP|c
Cincinnati|CVG|e
St Louis|STL|c
Pittsburgh|PIT|e
Greensboro|GSO|e
Lincoln|LNK|c
Anchorage|ANC|k
Plano|DFW|c
Orlando|MCO|e
Irvine|SNA|p
Newark|EWR|e
Durham|RDU|e
Chula Vista|SAN|p
Toledo|TOL|e
Fort Wayne|FWA|e
St Petersburg|PIE|e
Laredo|LRD|c
Madison|MSN|c
Chandler|PHX|a
Lubbock|LBB|c
Scottsdale|PHX|a
Reno|RNO|p
Buffalo|BUF|e
Gilbert|PHX|a
Glendale|PHX|a
North Las Vegas|LAS|p
Chesapeake|ORF|e
Norfolk|ORF|e
Winston-Salem|INT|e
Fremont|SJC|p
Garland|DFW|c
Irving|DFW|c
Richmond|RIC|e
Boise|BOI|m
Spokane|GEG|p
Baton Rouge|BTR|c
Tacoma|SEA|p
Charlotte|CLT|e
Fort Lauderdale|FLL|e
West Palm Beach|PBI|e
Savannah|SAV|e
Charleston|CHS|e
Myrtle Beach|MYR|e
Key West|EYW|e
Naples|RSW|e
Sarasota|SRQ|e
Palm Springs|PSP|p
Santa Barbara|SBA|p
Monterey|MRY|p
Napa|SFO|p
Sonoma|STS|p
Lake Tahoe|RNO|p
Aspen|ASE|m
Vail|EGE|m
Park City|SLC|m
Salt Lake City|SLC|m
Jackson Hole|JAC|m
Sedona|FLG|a
Flagstaff|FLG|a
Grand Canyon|FLG|a
Santa Fe|SAF|m
Taos|SAF|m
Maui|OGG|h
Kauai|LIH|h
Kona|KOA|h
Hilo|ITO|h
Juneau|JNU|k
Fairbanks|FAI|k
Portland Maine|PWM|e
Burlington|BTV|e
Newport|PVD|e
Cape Cod|HYA|e
Nantucket|ACK|e
Hilton Head|HHH|e
Williamsburg|PHF|e
Asheville|AVL|e
Knoxville|TYS|e
Gatlinburg|TYS|e
Branson|BKG|c
Hot Springs|HOT|c
Gulf Shores|PNS|c
Destin|VPS|c
Pensacola|PNS|c
South Padre Island|BRO|c
San Juan|SJU|r'''

WORLD='''London|United Kingdom|LHR
Edinburgh|United Kingdom|EDI
Manchester|United Kingdom|MAN
Bath|United Kingdom|BRS
Oxford|United Kingdom|LHR
Dublin|Ireland|DUB
Paris|France|CDG
Nice|France|NCE
Lyon|France|LYS
Bordeaux|France|BOD
Cannes|France|NCE
Chamonix|France|GVA
Rome|Italy|FCO
Milan|Italy|MXP
Venice|Italy|VCE
Florence|Italy|FLR
Naples Italy|Italy|NAP
Amalfi Coast|Italy|NAP
Lake Como|Italy|MXP
Sicily|Italy|CTA
Barcelona|Spain|BCN
Madrid|Spain|MAD
Seville|Spain|SVQ
Valencia|Spain|VLC
Malaga|Spain|AGP
Mallorca|Spain|PMI
Ibiza|Spain|IBZ
Lisbon|Portugal|LIS
Porto|Portugal|OPO
Algarve|Portugal|FAO
Madeira|Portugal|FNC
Amsterdam|Netherlands|AMS
Rotterdam|Netherlands|RTM
Brussels|Belgium|BRU
Bruges|Belgium|BRU
Berlin|Germany|BER
Munich|Germany|MUC
Frankfurt|Germany|FRA
Hamburg|Germany|HAM
Vienna|Austria|VIE
Salzburg|Austria|SZG
Zurich|Switzerland|ZRH
Geneva|Switzerland|GVA
Lucerne|Switzerland|ZRH
Interlaken|Switzerland|ZRH
Zermatt|Switzerland|GVA
Copenhagen|Denmark|CPH
Stockholm|Sweden|ARN
Oslo|Norway|OSL
Bergen|Norway|BGO
Helsinki|Finland|HEL
Reykjavik|Iceland|KEF
Prague|Czech Republic|PRG
Budapest|Hungary|BUD
Warsaw|Poland|WAW
Krakow|Poland|KRK
Athens|Greece|ATH
Santorini|Greece|JTR
Mykonos|Greece|JMK
Crete|Greece|HER
Rhodes|Greece|RHO
Dubrovnik|Croatia|DBV
Split|Croatia|SPU
Zagreb|Croatia|ZAG
Ljubljana|Slovenia|LJU
Kotor|Montenegro|TIV
Istanbul|Turkey|IST
Cappadocia|Turkey|ASR
Antalya|Turkey|AYT
Dubai|United Arab Emirates|DXB
Abu Dhabi|United Arab Emirates|AUH
Doha|Qatar|DOH
Muscat|Oman|MCT
Riyadh|Saudi Arabia|RUH
Jeddah|Saudi Arabia|JED
Amman|Jordan|AMM
Petra|Jordan|AMM
Tel Aviv|Israel|TLV
Jerusalem|Israel|TLV
Cairo|Egypt|CAI
Luxor|Egypt|LXR
Marrakech|Morocco|RAK
Casablanca|Morocco|CMN
Cape Town|South Africa|CPT
Johannesburg|South Africa|JNB
Nairobi|Kenya|NBO
Zanzibar|Tanzania|ZNZ
Serengeti|Tanzania|JRO
Seychelles|Seychelles|SEZ
Mauritius|Mauritius|MRU
Tokyo|Japan|HND
Kyoto|Japan|KIX
Osaka|Japan|KIX
Sapporo|Japan|CTS
Fukuoka|Japan|FUK
Hiroshima|Japan|HIJ
Okinawa|Japan|OKA
Seoul|South Korea|ICN
Busan|South Korea|PUS
Jeju|South Korea|CJU
Beijing|China|PEK
Shanghai|China|PVG
Chengdu|China|CTU
Xi'an|China|XIY
Hong Kong|Hong Kong|HKG
Macau|Macau|MFM
Taipei|Taiwan|TPE
Singapore|Singapore|SIN
Bangkok|Thailand|BKK
Phuket|Thailand|HKT
Chiang Mai|Thailand|CNX
Krabi|Thailand|KBV
Koh Samui|Thailand|USM
Hanoi|Vietnam|HAN
Ho Chi Minh City|Vietnam|SGN
Da Nang|Vietnam|DAD
Hoi An|Vietnam|DAD
Siem Reap|Cambodia|SAI
Luang Prabang|Laos|LPQ
Kuala Lumpur|Malaysia|KUL
Penang|Malaysia|PEN
Langkawi|Malaysia|LGK
Bali|Indonesia|DPS
Ubud|Indonesia|DPS
Jakarta|Indonesia|CGK
Lombok|Indonesia|LOP
Manila|Philippines|MNL
Cebu|Philippines|CEB
Palawan|Philippines|PPS
Boracay|Philippines|MPH
New Delhi|India|DEL
Mumbai|India|BOM
Bengaluru|India|BLR
Hyderabad|India|HYD
Chennai|India|MAA
Kolkata|India|CCU
Jaipur|India|JAI
Udaipur|India|UDR
Agra|India|DEL
Goa|India|GOI
Kochi|India|COK
Munnar|India|COK
Varanasi|India|VNS
Rishikesh|India|DED
Shimla|India|SLV
Srinagar|India|SXR
Kathmandu|Nepal|KTM
Pokhara|Nepal|PKR
Paro|Bhutan|PBH
Colombo|Sri Lanka|CMB
Galle|Sri Lanka|CMB
Maldives|Maldives|MLE
Sydney|Australia|SYD
Melbourne|Australia|MEL
Brisbane|Australia|BNE
Perth|Australia|PER
Adelaide|Australia|ADL
Cairns|Australia|CNS
Gold Coast|Australia|OOL
Hobart|Australia|HBA
Uluru|Australia|AYQ
Auckland|New Zealand|AKL
Queenstown|New Zealand|ZQN
Wellington|New Zealand|WLG
Christchurch|New Zealand|CHC
Rotorua|New Zealand|ROT
Fiji|Fiji|NAN
Bora Bora|French Polynesia|BOB
Tahiti|French Polynesia|PPT
Toronto|Canada|YYZ
Vancouver|Canada|YVR
Montreal|Canada|YUL
Quebec City|Canada|YQB
Calgary|Canada|YYC
Banff|Canada|YYC
Whistler|Canada|YVR
Ottawa|Canada|YOW
Victoria|Canada|YYJ
Mexico City|Mexico|MEX
Cancun|Mexico|CUN
Tulum|Mexico|CUN
Playa del Carmen|Mexico|CUN
Los Cabos|Mexico|SJD
Puerto Vallarta|Mexico|PVR
Oaxaca|Mexico|OAX
Guadalajara|Mexico|GDL
Havana|Cuba|HAV
Nassau|Bahamas|NAS
Montego Bay|Jamaica|MBJ
Punta Cana|Dominican Republic|PUJ
Aruba|Aruba|AUA
Turks and Caicos|Turks and Caicos|PLS
Barbados|Barbados|BGI
St Lucia|Saint Lucia|UVF
Cayman Islands|Cayman Islands|GCM
San Jose Costa Rica|Costa Rica|SJO
La Fortuna|Costa Rica|SJO
Manuel Antonio|Costa Rica|SJO
Panama City|Panama|PTY
Cartagena|Colombia|CTG
Bogota|Colombia|BOG
Medellin|Colombia|MDE
Lima|Peru|LIM
Cusco|Peru|CUZ
Machu Picchu|Peru|CUZ
Quito|Ecuador|UIO
Galapagos|Ecuador|GPS
Buenos Aires|Argentina|EZE
Mendoza|Argentina|MDZ
Iguazu Falls|Argentina|IGR
Rio de Janeiro|Brazil|GIG
Sao Paulo|Brazil|GRU
Santiago|Chile|SCL
Patagonia|Chile|PUQ
Easter Island|Chile|IPC'''

ALIASES={'nyc':'New York','new york city':'New York','manhattan':'New York','ny':'New York',
    'la':'Los Angeles','l.a.':'Los Angeles','sf':'San Francisco','san fran':'San Francisco',
    'dc':'Washington','washington dc':'Washington','washington d.c.':'Washington',
    'vegas':'Las Vegas','phx':'Phoenix','delhi':'New Delhi','bangalore':'Bengaluru','bombay':'Mumbai',
    'saigon':'Ho Chi Minh City','saint louis':'St Louis','st. louis':'St Louis',
    'hawaii':'Honolulu','oahu':'Honolulu','puerto rico':'San Juan','tahoe':'Lake Tahoe',
    'amalfi':'Amalfi Coast','cabo':'Los Cabos','st lucia':'St Lucia','st. lucia':'St Lucia'}


def cities():
    zones={'e':'America/New_York','c':'America/Chicago','p':'America/Los_Angeles',
        'm':'America/Denver','a':'America/Phoenix','h':'Pacific/Honolulu','k':'America/Anchorage','r':'America/Puerto_Rico'}
    rows=[{'name':n,'country':'United States','iata':a,'timezone':zones[z]} for n,a,z in (line.split('|') for line in US.splitlines())]
    rows += [{'name':n,'country':c,'iata':a,'timezone':'UTC'} for n,c,a in (line.split('|') for line in WORLD.splitlines())]
    return rows
