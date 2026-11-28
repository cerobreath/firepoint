export type TeamMember = {
  name: string
  role: string
  background: string
}

export const team = {
  name: "Warhammer NASA 40k",
  event: "CASSINI Hackathon 2026 · Ukraine",
  challenge: "Fire Point: Space-to-Ground Thermal Intelligence",
  members: [
    {
      name: "Bogdan Nahornyy",
      role: "Infrastructure & backend",
      background:
        "DevOps engineer, CTF team captain. Master's student, Chernihiv Polytechnic.",
    },
    {
      name: "Denys Lysenok",
      role: "Map interface and UX",
      background:
        "Frontend engineer (React, TypeScript, CI). Master's student, Chernihiv Polytechnic.",
    },
    {
      name: "Andrii Savenko",
      role: "Team member",
      background: "Master's student, Chernihiv Polytechnic.",
    },
    {
      name: "Mariia Chornonoh",
      role: "Team member",
      background: "Student, Borys Grinchenko Kyiv Metropolitan University.",
    },
  ] satisfies TeamMember[],
  trackRecord: [
    "FlyForge CTF (SET University, 2026): 2nd place",
    "LNTU CyberHackathon 2026: 2nd place",
    "INT20H 2026: top-5 DevOps",
    "Cyber Security Universiade 2026 qualifier: 15th of 86",
    "εmul: open-source firmware + circuit co-simulator, presented at FOSS 2026",
    "DigitUni: university platform in production at Chernihiv Polytechnic",
  ],
} as const
