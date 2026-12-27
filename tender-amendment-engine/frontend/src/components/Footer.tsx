import { Heart } from 'lucide-react'

const contributors = [
  { name: 'Harsh Gupta', profile: 'https://www.linkedin.com/in/harsh-gupta-56612b344/' },
  { name: 'Abhigyan Dwivedi', profile: 'https://www.linkedin.com/in/abhigyan-dwivedi' },
  { name: 'Bilal Ahmed', profile: 'https://www.linkedin.com/in/bilal-ahmed-seven/' },
  { name: 'Harsh Gupta', profile: 'https://www.linkedin.com/in/harsh-gupta-9555hg/' },
]

export function Footer() {
  return (
    <footer className="mt-auto border-t-2 border-black bg-white px-4 py-3 text-center text-xs font-medium text-slate-700">
      <div className="mx-auto flex max-w-6xl flex-col items-center justify-center gap-1 lg:flex-row lg:gap-2">
        <span className="inline-flex items-center gap-1.5 font-semibold text-black">
          Made with <Heart aria-hidden className="size-3.5 fill-[#ff5ca8] text-black" />
          <span className="sr-only">love</span> by
        </span>
        <ul className="grid grid-cols-2 gap-x-4 sm:flex sm:gap-0">
          {contributors.map(({ name, profile }, index) => (
            <li key={profile} className="flex items-center justify-center">
              {index > 0 && (
                <span aria-hidden className="mx-2 hidden text-slate-400 sm:inline">
                  ·
                </span>
              )}
              <a
                href={profile}
                target="_blank"
                rel="noopener noreferrer"
                className="py-1 font-bold text-black underline-offset-4 hover:bg-[#ffe14d] hover:underline focus-visible:outline-2 focus-visible:outline-[#ff5ca8]"
              >
                {name}
              </a>
            </li>
          ))}
        </ul>
        <span>
          for{' '}
          <a
            href="https://www.goabuilds.com/"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-block border-[1.5px] border-black bg-[#ff5ca8] px-1.5 py-0.5 font-bold text-black hover:bg-[#ff7ab8] focus-visible:outline-2 focus-visible:outline-[#ff5ca8]"
          >
            Goa Buildathon 27
          </a>
        </span>
      </div>
    </footer>
  )
}
