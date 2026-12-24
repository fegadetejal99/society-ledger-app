    const API_BASE = ((window.APP_CONFIG && window.APP_CONFIG.API_BASE_URL) || "http://127.0.0.1:8080").replace(/\/+$/, "");
    const MONTHS_EN = ["","January","February","March","April","May","June","July","August","September","October","November","December"];
    const MONTHS_MR = ["","जानेवारी","फेब्रुवारी","मार्च","एप्रिल","मे","जून","जुलै","ऑगस्ट","सप्टेंबर","ऑक्टोबर","नोव्हेंबर","डिसेंबर"];
    const LANG_OPTIONS = [
      { code: "en", label: "English", locale: "en-IN" },
      { code: "hi", label: "हिन्दी", locale: "hi-IN" },
      { code: "mr", label: "मराठी", locale: "mr-IN" },
      { code: "ta", label: "தமிழ்", locale: "ta-IN" },
      { code: "te", label: "తెలుగు", locale: "te-IN" },
      { code: "kn", label: "ಕನ್ನಡ", locale: "kn-IN" },
      { code: "ml", label: "മലയാളം", locale: "ml-IN" },
    ];
    const MONTHS_BY_LANG = {
      en: MONTHS_EN,
      hi: ["","जनवरी","फ़रवरी","मार्च","अप्रैल","मई","जून","जुलाई","अगस्त","सितंबर","अक्टूबर","नवंबर","दिसंबर"],
      mr: MONTHS_MR,
      ta: ["","ஜனவரி","பிப்ரவரி","மார்ச்","ஏப்ரல்","மே","ஜூன்","ஜூலை","ஆகஸ்ட்","செப்டம்பர்","அக்டோபர்","நவம்பர்","டிசம்பர்"],
      te: ["","జనవరి","ఫిబ్రవరి","మార్చి","ఏప్రిల్","మే","జూన్","జూలై","ఆగస్టు","సెప్టెంబర్","అక్టోబర్","నవంబర్","డిసెంబర్"],
      kn: ["","ಜನವರಿ","ಫೆಬ್ರವರಿ","ಮಾರ್ಚ್","ಏಪ್ರಿಲ್","ಮೇ","ಜೂನ್","ಜುಲೈ","ಆಗಸ್ಟ್","ಸೆಪ್ಟೆಂಬರ್","ಅಕ್ಟೋಬರ್","ನವೆಂಬರ್","ಡಿಸೆಂಬರ್"],
      ml: ["","ജനുവരി","ഫെബ്രുവരി","മാർച്ച്","ഏപ്രിൽ","മേയ്","ജൂൺ","ജൂലൈ","ഓഗസ്റ്റ്","സെപ്റ്റംബർ","ഒക്ടോബർ","നവംബർ","ഡിസംബർ"],
    };
    const getMonthNames = (code = lang) => MONTHS_BY_LANG[code] || MONTHS_EN;
    const savedLang = localStorage.getItem("app_lang") || "en";

    let lang = LANG_OPTIONS.some((item) => item.code === savedLang) ? savedLang : "en";
    let mainTab = "members";
    let loanFilter = "ALL";
    let societies = [];
    let activeSocietyId = localStorage.getItem("active_society_id") || "default";
    let months = [];
    let currentMonthId = null;
    let currentSheet = null;
    let editingMemberId = null;
    let memberWhatsappMember = null;
    let memberWhatsappPayload = null;
    let fineManuallyEdited = false;
    let interestManuallyEdited = false;
    let authState = { pin_enabled: false, unlocked: true };
    let treasurerToken = sessionStorage.getItem(`treasurer_token_${activeSocietyId}`) || "";
